"""Rewrites narration wording for a sequence of beats after they've been
manually reordered in the editing UI.

plan_beats.py's narrative_excerpt is a verbatim, contiguous slice of the
original narrative, written assuming beats play in their original order
(transitions like "then"/"meanwhile", pronouns referring to the previous
beat). Reordering the shots in the Sequence timeline (src/server.py's
/api/timeline/reorder) moves each shot's narration along with its clip, so
without this step the concatenated voiceover would read the story's
sentences out of order. This module asks the LLM to lightly re-word each
segment -- not resummarize it -- so the segments read as one coherent
narration in whatever order the editor has arranged them.
"""
import json
import os

from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(
    api_key=os.getenv("OPENROUTER_API_KEY"),
    base_url="https://openrouter.ai/api/v1"
)

MODEL = "openai/gpt-4o-mini"

SYSTEM_PROMPT = """You are a video editor's narration assistant. You are given a sequence of \
narration segments, each tagged with a SLOT id. Each was originally written as a verbatim slice \
of a narrative meant to be read in a different order. The editor has deliberately re-sequenced \
them into the SLOT order given below -- this new order is intentional, even if it doesn't match \
what you'd guess was the original story order. Do not restore or guess at the "natural" order.

Lightly rewrite the wording of each segment -- transitions, pronouns, connecting words like \
"then"/"meanwhile"/"finally" -- ONLY so that, read slot by slot in the exact SLOT order given, \
they flow as one coherent continuous narration.

Rules:
- Keep every segment in its own SLOT. Never move a segment's content to a different SLOT id.
- Preserve each segment's core content and meaning. Do not summarize, drop, or add facts.
- Keep each segment close to its original length -- its length drives how long the video shot \
under it needs to be; a much shorter or longer rewrite will make the narration not fit its clip.
- Return one rewritten segment per SLOT, each tagged with its original SLOT id.
- Return JSON: {"excerpts": [{"slot": <id>, "text": "..."}, ...]}
Return only valid JSON, no explanation."""


def renarrate(excerpts: list[str]) -> list[str]:
    """Given narration excerpts in their new playback order, lightly rewrite
    transition wording so they read as one coherent story in that order.

    Matches the LLM's output back to input positions by an explicit SLOT id
    rather than by array order -- gpt-4o-mini reliably "corrects" a shuffled
    sequence back to what it infers was the original story order, silently
    returning segments in that order instead of the SLOT order requested
    (observed: a 4-segment reorder came back with segment text in its
    original 1-2-3-4 order despite being asked for order 4-3-2-1, with no
    error or count mismatch to catch). Tagging each segment and mapping the
    response back by id catches that failure mode instead of silently
    mis-pairing text with the wrong shot.

    Falls back to the original excerpts unchanged if the LLM call fails, or
    returns something that doesn't map cleanly back onto the input slots --
    a reorder should never fail outright just because this rewrite step had
    a hiccup."""
    if len(excerpts) <= 1:
        return list(excerpts)

    tagged = "\n".join(f"SLOT {i}: {e}" for i, e in enumerate(excerpts))
    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Segments in new SLOT order:\n{tagged}"}
            ],
            response_format={"type": "json_object"},
            temperature=0.3,
            max_tokens=2048,
        )
        data = json.loads(response.choices[0].message.content)
        rewritten = data.get("excerpts")
        if isinstance(rewritten, list) and len(rewritten) == len(excerpts):
            by_slot = {}
            for item in rewritten:
                if not isinstance(item, dict) or "slot" not in item or "text" not in item:
                    by_slot = None
                    break
                try:
                    slot = int(item["slot"])
                except (TypeError, ValueError):
                    by_slot = None
                    break
                by_slot[slot] = str(item["text"])
            if by_slot is not None and set(by_slot.keys()) == set(range(len(excerpts))):
                return [by_slot[i] for i in range(len(excerpts))]
        print(f"  renarrate_beats: LLM response didn't map cleanly onto {len(excerpts)} slots, "
              f"keeping original wording")
    except Exception as e:
        print(f"  renarrate_beats: LLM call failed ({e}), keeping original wording")

    return list(excerpts)
