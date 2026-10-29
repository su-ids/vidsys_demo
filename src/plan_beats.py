import difflib
import json
import os
import re
import sys
from pathlib import Path
from openai import OpenAI
from dotenv import load_dotenv

from vocab import ATTRIBUTE_VOCAB, OBJECT_VOCAB

load_dotenv()

client = OpenAI(
    api_key=os.getenv("OPENROUTER_API_KEY"),
    base_url="https://openrouter.ai/api/v1"
)

MODEL = "openai/gpt-4o-mini"

# Excerpts must reconstruct the original narrative closely enough that the
# voiceover (built from concatenating them) is a faithful reading of it, not
# a paraphrase. Below this similarity, fall back to a deterministic sentence
# split instead of trusting the LLM's excerpts.
EXCERPT_SIMILARITY_THRESHOLD = 0.85

DEFAULT_MATCH_K = 50
DEFAULT_TOPK = 8

VALID_ATTRIBUTES = set(ATTRIBUTE_VOCAB.keys())

QUERY_GRAMMAR_PROMPT = f"""
- query: a JSON object telling the retrieval engine how to find a matching clip for this
  beat, built by nesting these functions (a small query language, not free text):
  - {{"op": "match", "text": "<visual search phrase>", "k": 50}} -- semantic search against
    the shot library. Always the innermost node of the query.
  - {{"op": "with_object", "object": "<value>", "min_count": 1, "input": <inner query>}} --
    only include this node if the beat clearly needs a specific subject/object visible.
    "object" MUST be exactly one of: {', '.join(OBJECT_VOCAB)}.
  - {{"op": "with_attribute", "attribute": "<name>", "value": "<value>", "input": <inner query>}} --
    only include this node if the beat clearly calls for a specific time of day, shot framing,
    or camera motion. "attribute" must be one of: {', '.join(sorted(VALID_ATTRIBUTES))}.
    Allowed values -- time_of_day: {', '.join(ATTRIBUTE_VOCAB['time_of_day'])};
    shot_type: {', '.join(ATTRIBUTE_VOCAB['shot_type'])};
    camera_motion: {', '.join(ATTRIBUTE_VOCAB['camera_motion'])}.
  - {{"op": "topk", "k": 8, "input": <inner query>}} -- always the outermost node.
  Most beats should just be topk(match(...)) with no filters -- only add with_object or
  with_attribute when that INDIVIDUAL beat's own content clearly calls for it.
  Never invent object or attribute values outside the lists given above.
"""

CONTINUITY_PROMPT = f"""
After writing all the beats, make ONE separate decision for the whole narrative: does it
follow a single continuous subject (the same specific animal/person/object) across two or
more beats, as opposed to describing different, unrelated subjects in different beats?

If yes, output a top-level "continuous_subject" field (a sibling of "beats", not inside
any beat):
  "continuous_subject": {{"category": "<one word from the object list: {', '.join(OBJECT_VOCAB)}>",
    "beat_ids": [<every beat_id that shows or refers to that subject, including the first
    beat that introduces it>]}}
This is applied automatically after you respond, so you do NOT need to also add
with_object for this subject inside those beats' own queries -- just list the beat_ids
here and it will be handled for you.

Include a beat in beat_ids whenever it is still describing the SAME ongoing moment/action
involving that subject, even if that beat's own wording is generic and doesn't name the
subject directly. Example: narrative split into beats "A kingfisher dives into the river"
/ "Its feathers catch the light" / "The scene shows the delicate dance between predator
and prey" / "The river flows on" -- beats 1-3 ALL belong in beat_ids (the kingfisher is
diving, its feathers are shown, and "predator and prey" IS the kingfisher's hunt, just
described abstractly) -- only the last beat (the river flowing on, no longer about the
kingfisher's action) is excluded. Do not require a beat to explicitly name the subject to
include it -- ask "is this beat still part of the same ongoing moment as the subject's
introduction?", not "does this beat's text literally mention the subject?".

If the narrative does not follow one continuous subject, output "continuous_subject": null.
"""

SYSTEM_PROMPT = f"""You are a video editor assistant. Given a narrative, break it into ordered beats.
Each beat is one short story moment that maps to roughly one video shot (3-10 seconds of
spoken narration when read aloud). Split at the CLAUSE level, not just the sentence level --
a single sentence often contains several distinct visual moments (e.g. a setting, then an
action, then a close-up detail) and should usually become 2-3 separate beats, not one. Err
on the side of MORE, SHORTER beats rather than fewer, longer ones: a two-sentence narrative
should typically produce 4-6 beats, not 2. A beat whose narrative_excerpt is longer than
about one clause is almost always wrong -- split it further.
Return a JSON object: {{"beats": [...], "continuous_subject": ... }}.
"beats" is an array; each beat must have:
- beat_id: integer starting from 1
- narrative_excerpt: the EXACT, VERBATIM, contiguous portion of the original narrative text
  that this beat covers. Do not paraphrase or summarize it. Every beat's narrative_excerpt
  concatenated together IN ORDER must reconstruct the entire original narrative exactly,
  with no gaps, no overlaps, and nothing left out.
- description: one sentence describing what should be seen on screen for this beat
  (this can paraphrase -- it's used for visual search, not for narration)
- mood: one word (calm, busy, dramatic, peaceful, energetic, melancholic)
- keywords: list of 3-5 search keywords describing this beat (for display only)
{QUERY_GRAMMAR_PROMPT}
{CONTINUITY_PROMPT}
Return only valid JSON, no explanation."""


def normalize(text):
    return " ".join(text.split())


def split_into_sentences(text):
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s for s in sentences if s]


def fallback_split_narrative(narrative, n_beats):
    """Deterministic sentence-based split, used when the LLM's excerpts don't
    reconstruct the original narrative closely enough to trust."""
    if n_beats <= 0:
        return []

    sentences = split_into_sentences(narrative)
    if not sentences:
        return [narrative] + [""] * (n_beats - 1)

    groups = [[] for _ in range(n_beats)]
    for i, sentence in enumerate(sentences):
        target = min(i * n_beats // len(sentences), n_beats - 1)
        groups[target].append(sentence)
    return [" ".join(g) for g in groups]


def validate_and_repair_excerpts(narrative, beats):
    reconstructed = normalize(" ".join(b.get("narrative_excerpt", "") for b in beats))
    original = normalize(narrative)
    similarity = difflib.SequenceMatcher(None, reconstructed, original).ratio()

    if similarity < EXCERPT_SIMILARITY_THRESHOLD:
        print(f"  Warning: LLM's narrative excerpts don't reconstruct the original "
              f"narrative closely enough (similarity={similarity:.2f}). "
              f"Falling back to a deterministic sentence split.")
        excerpts = fallback_split_narrative(narrative, len(beats))
        for beat, excerpt in zip(beats, excerpts):
            beat["narrative_excerpt"] = excerpt
    else:
        print(f"  Narrative excerpts reconstruct the original narrative "
              f"(similarity={similarity:.2f}).")

    return beats


def default_query(beat):
    """Fallback query: a plain match+topk, equivalent to the pipeline's
    pre-ClipSet retrieval. Used when the LLM's query is missing or doesn't
    follow the grammar -- same "retry once, then repair deterministically"
    philosophy as validate_and_repair_excerpts above."""
    text = beat.get("description") or " ".join(beat.get("keywords", [])) or beat.get("narrative_excerpt", "")
    return {"op": "topk", "k": DEFAULT_TOPK, "input": {"op": "match", "text": text, "k": DEFAULT_MATCH_K}}


def validate_query(expr):
    """Recursively check a query expression follows the grammar and only
    references vocabulary that tag_shots_clip.py actually tagged shots
    with -- an object/attribute value outside that vocabulary is guaranteed
    to match nothing, so it's treated as invalid, not just unusual."""
    if not isinstance(expr, dict) or "op" not in expr:
        return False
    op = expr["op"]

    if op == "match":
        return isinstance(expr.get("text"), str) and bool(expr["text"].strip())

    if op == "with_object":
        return (
            expr.get("object") in OBJECT_VOCAB
            and isinstance(expr.get("input"), dict)
            and validate_query(expr["input"])
        )

    if op == "with_attribute":
        attr = expr.get("attribute")
        return (
            attr in VALID_ATTRIBUTES
            and expr.get("value") in ATTRIBUTE_VOCAB.get(attr, [])
            and isinstance(expr.get("input"), dict)
            and validate_query(expr["input"])
        )

    if op == "topk":
        return (
            isinstance(expr.get("k"), int)
            and isinstance(expr.get("input"), dict)
            and validate_query(expr["input"])
        )

    return False


def validate_and_repair_queries(beats):
    for beat in beats:
        if not validate_query(beat.get("query")):
            print(f"  Beat {beat.get('beat_id')}: invalid/missing query, "
                  f"falling back to a plain match+topk query.")
            beat["query"] = default_query(beat)
    return beats


def find_with_object_value(expr):
    """Walk a query expression tree top-down and return the object value of
    the first with_object node found, or None if there isn't one."""
    if not isinstance(expr, dict):
        return None
    if expr.get("op") == "with_object":
        return expr.get("object")
    if "input" in expr:
        return find_with_object_value(expr["input"])
    return None


def set_with_object_value(expr, new_value):
    """Walk a query expression tree top-down and overwrite the object value
    of the first with_object node found. Mutates and returns expr."""
    if not isinstance(expr, dict):
        return expr
    if expr.get("op") == "with_object":
        expr["object"] = new_value
        return expr
    if "input" in expr:
        expr["input"] = set_with_object_value(expr["input"], new_value)
    return expr


def set_match_text(expr, text):
    """Walk a query expression tree down to the innermost match node and
    overwrite its search text. Mutates and returns expr."""
    if not isinstance(expr, dict):
        return expr
    if expr.get("op") == "match":
        expr["text"] = text
        return expr
    if "input" in expr:
        expr["input"] = set_match_text(expr["input"], text)
    return expr


def enforce_match_text_from_description(beats):
    """The LLM writes match()'s search text and a beat's description as two
    independent free-text fields in the same response -- nothing ties them
    together, so they can silently diverge (seen in practice: a beat's
    description named the narrative's subject explicitly, but match's text
    dropped that word because it tracked the beat's own keywords list
    instead, retrieving an unrelated animal). Overwrite match's text with
    description unconditionally, same fix pattern as
    apply_continuous_subject() below -- don't trust the LLM to keep several
    free-text outputs consistent with each other, enforce it in code so
    there's only one field driving both display and search."""
    for beat in beats:
        description = beat.get("description")
        if description:
            beat["query"] = set_match_text(beat.get("query"), description)
    return beats


def inject_or_set_with_object(expr, category):
    """Ensure a query expression tree has a with_object node set to
    `category`, inserting one under the outermost node if none exists yet."""
    if find_with_object_value(expr) is not None:
        return set_with_object_value(expr, category)
    if not isinstance(expr, dict) or "input" not in expr:
        return {"op": "with_object", "object": category, "min_count": 1, "input": expr}
    expr["input"] = {"op": "with_object", "object": category, "min_count": 1, "input": expr["input"]}
    return expr


def apply_continuous_subject(beats, continuous_subject):
    """Deterministically apply the LLM's single, narrative-level continuity
    decision to the listed beats' queries. This replaced an earlier approach
    that asked the LLM to independently compose an identical with_object
    node inside every relevant beat's own nested query JSON -- that turned
    out unreliable in practice (the LLM would often add the filter to only
    some of the relevant beats, or pick a different object value per beat).
    Asking for one flat, simple decision here and applying it in code is far
    more reliable than asking for the same repeated judgment many times."""
    if not isinstance(continuous_subject, dict):
        return beats

    category = continuous_subject.get("category")
    beat_ids = continuous_subject.get("beat_ids")

    if category not in OBJECT_VOCAB or not isinstance(beat_ids, list):
        print(f"  Warning: continuous_subject field is malformed ({continuous_subject!r}), ignoring it.")
        return beats

    target_ids = {int(b) for b in beat_ids if str(b).lstrip("-").isdigit()}
    applied = []
    for beat in beats:
        if beat.get("beat_id") in target_ids:
            beat["query"] = inject_or_set_with_object(beat.get("query"), category)
            applied.append(beat["beat_id"])

    if applied:
        print(f"  Continuous subject '{category}' applied to beats: {applied}")

    return beats


def _call_llm(narrative: str) -> list[dict]:
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Narrative: {narrative}"}
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
        # Each beat's nested query expression adds real length on top of
        # narrative_excerpt/description/keywords -- longer narratives (more
        # beats) can exceed a small default and get cut off mid-JSON. Left
        # generous rather than tightly sized to a specific beat count.
        max_tokens=4096,
    )

    content = response.choices[0].message.content
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        # Truncated/malformed output -- treat like "no beats" so the
        # existing retry-once-then-raise logic in decompose_narrative
        # handles it uniformly instead of crashing here.
        return [], None

    # handle both {"beats": [...], "continuous_subject": ...} and bare [...] responses
    if isinstance(data, list):
        return data, None
    beats = data.get("beats", data.get("shots", list(data.values())[0]))
    return beats, data.get("continuous_subject")


def decompose_narrative(narrative: str) -> list[dict]:
    beats, continuous_subject = _call_llm(narrative)

    if not beats:
        # LLM occasionally returns an empty/malformed beat list -- retry
        # once before giving up, since this is usually a transient hiccup.
        print("  Warning: LLM returned no beats, retrying once...")
        beats, continuous_subject = _call_llm(narrative)

    if not beats:
        raise ValueError(
            "LLM returned no beats for this narrative after retrying. "
            "Try rephrasing or shortening the narrative and running again."
        )

    beats = validate_and_repair_excerpts(narrative, beats)
    beats = validate_and_repair_queries(beats)
    beats = enforce_match_text_from_description(beats)
    beats = apply_continuous_subject(beats, continuous_subject)
    return beats


def main():
    narrative = (
        sys.argv[1]
        if len(sys.argv) > 1
        else "A quiet city wakes up: empty streets at dawn, then the rush-hour crowd, ending on a calm rooftop at sunset."
    )

    print(f"Narrative: {narrative}")
    print("\nDecomposing into beats...\n")

    beats = decompose_narrative(narrative)

    for beat in beats:
        print(f"Beat {beat['beat_id']}: {beat['description']}")
        print(f"  Narrative excerpt: \"{beat['narrative_excerpt']}\"")
        print(f"  Mood: {beat['mood']}")
        print(f"  Keywords: {', '.join(beat['keywords'])}")
        print(f"  Query: {json.dumps(beat['query'])}")
        print()

    output_path = Path(__file__).parent.parent / "data" / "beats.json"
    with open(output_path, "w") as f:
        json.dump({"narrative": narrative, "beats": beats}, f, indent=2)

    print(f"Saved to {output_path}")


if __name__ == "__main__":
    main()
