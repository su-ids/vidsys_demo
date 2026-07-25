"""On-ramps (project spec F1): a handful of suggested example narratives so
a first-time user doesn't stare at a blank textbox. Grounded in what's
actually in the library -- generated from the real object/attribute tag
frequencies in shot_tags.json (from tag_shots_clip.py), not made up, so
these examples are reasonably guaranteed to retrieve well rather than
being wishful narratives the library can't actually match.
"""
import json
import os
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

DATA_DIR = Path(__file__).parent.parent / "data"
SHOT_TAGS_JSON = DATA_DIR / "embeddings" / "shot_tags.json"
EXAMPLE_NARRATIVES_JSON = DATA_DIR / "example_narratives.json"

MODEL = "openai/gpt-4o-mini"
N_EXAMPLES = 100
BATCH_SIZE = 20  # ask the LLM for this many per call, not all N_EXAMPLES at once --
                 # a single huge JSON response risks truncation (seen elsewhere in
                 # this project) and tends to lose per-item variety in one giant batch
TOP_OBJECTS = 15

client = OpenAI(api_key=os.getenv("OPENROUTER_API_KEY"), base_url="https://openrouter.ai/api/v1")


def top_library_content():
    with open(SHOT_TAGS_JSON) as f:
        tags = json.load(f)

    obj_counter = Counter()
    attr_counters = {"time_of_day": Counter(), "shot_type": Counter(), "camera_motion": Counter()}
    for shot_tags in tags.values():
        obj_counter.update(shot_tags["objects"])
        for attr, value in shot_tags["attributes"].items():
            attr_counters[attr][value] += 1

    return (
        [obj for obj, _ in obj_counter.most_common(TOP_OBJECTS)],
        {attr: [v for v, _ in counter.most_common()] for attr, counter in attr_counters.items()},
    )


def generate_examples_batch(top_objects, attributes, batch_size, avoid=None):
    avoid = avoid or []
    avoid_note = ""
    if avoid:
        sample = avoid[-15:]  # keep the prompt short -- just enough to steer away from repeats
        avoid_note = (
            "\nAvoid repeating subjects/scenes already used in these existing examples "
            f"(write about different animals, moods, or moments instead): {json.dumps(sample)}\n"
        )

    prompt = f"""This is a video library of BBC/Attenborough-style nature documentary footage.
The most common subjects actually present in the library are: {', '.join(top_objects)}.
Time-of-day present: {', '.join(attributes['time_of_day'])}.
Shot types present: {', '.join(attributes['shot_type'])}.
{avoid_note}
Write {batch_size} short example narratives (2-3 sentences each) that a first-time user of a
narrative-to-video tool could click as a starting point. Each should:
- Be grounded in subjects from the list above (don't invent content the library doesn't have,
  e.g. no cities, no space, no fantasy).
- Read like an evocative nature-documentary narration, not a shot list.
- Cover a different mood/subject than the others (vary predator/prey, time of day, scale).

Return only valid JSON: {{"narratives": ["...", "...", ...]}}"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0.9,
        max_tokens=1536,
    )
    data = json.loads(response.choices[0].message.content)
    return data["narratives"]


def generate_examples(top_objects, attributes, n_total):
    """Generate n_total narratives across multiple smaller LLM calls rather
    than one giant request -- a single huge JSON response risks truncation
    (a real bug hit elsewhere in this project) and one big batch tends to
    produce more repetitive, samey examples than several smaller ones."""
    all_narratives = []
    while len(all_narratives) < n_total:
        remaining = n_total - len(all_narratives)
        batch = generate_examples_batch(
            top_objects, attributes, min(BATCH_SIZE, remaining), avoid=all_narratives
        )
        all_narratives.extend(batch)
        print(f"  Generated {len(all_narratives)}/{n_total}...")
    return all_narratives[:n_total]


def main():
    print("Reading library content tags...")
    top_objects, attributes = top_library_content()
    print(f"  Top objects: {top_objects}")

    print(f"\nGenerating {N_EXAMPLES} example narratives...")
    narratives = generate_examples(top_objects, attributes, N_EXAMPLES)

    with open(EXAMPLE_NARRATIVES_JSON, "w") as f:
        json.dump({"narratives": narratives}, f, indent=2)

    print(f"\nSaved {len(narratives)} example narratives to {EXAMPLE_NARRATIVES_JSON}")


if __name__ == "__main__":
    main()
