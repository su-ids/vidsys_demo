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
N_EXAMPLES = 6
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


def generate_examples(top_objects, attributes):
    prompt = f"""This is a video library of BBC/Attenborough-style nature documentary footage.
The most common subjects actually present in the library are: {', '.join(top_objects)}.
Time-of-day present: {', '.join(attributes['time_of_day'])}.
Shot types present: {', '.join(attributes['shot_type'])}.

Write {N_EXAMPLES} short example narratives (2-3 sentences each) that a first-time user of a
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
        temperature=0.8,
        max_tokens=1024,
    )
    data = json.loads(response.choices[0].message.content)
    return data["narratives"]


def main():
    print("Reading library content tags...")
    top_objects, attributes = top_library_content()
    print(f"  Top objects: {top_objects}")

    print(f"\nGenerating {N_EXAMPLES} example narratives...")
    narratives = generate_examples(top_objects, attributes)

    with open(EXAMPLE_NARRATIVES_JSON, "w") as f:
        json.dump({"narratives": narratives}, f, indent=2)

    print(f"\nSaved {len(narratives)} example narratives to {EXAMPLE_NARRATIVES_JSON}:\n")
    for n in narratives:
        print(f"  - {n}")


if __name__ == "__main__":
    main()
