import json
import os
import sys
from pathlib import Path
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(
    api_key=os.getenv("OPENROUTER_API_KEY"),
    base_url="https://openrouter.ai/api/v1"
)

MODEL = "openai/gpt-4o-mini"

SYSTEM_PROMPT = """You are a video editor assistant. Given a narrative, break it into ordered beats.
Each beat is one short story moment that maps to roughly one video shot (3-10 seconds).
Return a JSON array of beats. Each beat must have:
- beat_id: integer starting from 1
- description: one sentence describing what should be seen on screen
- mood: one word (calm, busy, dramatic, peaceful, energetic, melancholic)
- keywords: list of 3-5 search keywords for finding a matching video clip

Return only valid JSON, no explanation."""

def decompose_narrative(narrative: str) -> list[dict]:
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Narrative: {narrative}"}
        ],
        response_format={"type": "json_object"},
        temperature=0.3
    )

    content = response.choices[0].message.content
    data = json.loads(content)

    # handle both {"beats": [...]} and [...] responses
    if isinstance(data, list):
        beats = data
    else:
        beats = data.get("beats", data.get("shots", list(data.values())[0]))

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
        print(f"  Mood: {beat['mood']}")
        print(f"  Keywords: {', '.join(beat['keywords'])}")
        print()

    output_path = Path(__file__).parent.parent / "data" / "beats.json"
    with open(output_path, "w") as f:
        json.dump({"narrative": narrative, "beats": beats}, f, indent=2)

    print(f"Saved to {output_path}")


if __name__ == "__main__":
    main()
