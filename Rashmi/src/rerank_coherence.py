import json
import os
import re
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import torch
from dotenv import load_dotenv
from openai import OpenAI
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

from build_timeline import MIN_SHOT_DURATION

load_dotenv()

DATA_DIR = Path(__file__).parent.parent / "data"
CLIPS_DIR = DATA_DIR / "clips_raw"
VSPD_SHOTS_DIR = Path(os.environ["VSPD_SHOTS_DIR"]) if os.environ.get("VSPD_SHOTS_DIR") else None
CANDIDATES_JSON = DATA_DIR / "candidates.json"


def resolve_clip_path(clip_filename):
    """Same fallback as render_video.py: the full VSPD index (19,613 shots)
    only has a subset physically copied into data/clips_raw."""
    local = CLIPS_DIR / clip_filename
    if local.exists():
        return local
    if VSPD_SHOTS_DIR is not None:
        external = VSPD_SHOTS_DIR / clip_filename
        if external.exists():
            return external
    return local

CLIP_MODEL_NAME = "openai/clip-vit-base-patch32"
TAGS_PER_SHOT = 5
VOCAB_SIZE = 40

client = OpenAI(api_key=os.getenv("OPENROUTER_API_KEY"), base_url="https://openrouter.ai/api/v1")
MODEL = "openai/gpt-4o-mini"

STOPWORDS = {
    "the", "and", "for", "are", "but", "not", "you", "with", "this", "that",
    "its", "his", "her", "they", "them", "than", "then", "into", "over",
    "some", "such", "will", "just", "now", "out", "who", "what", "when",
    "where", "have", "has", "had", "was", "were", "been", "being", "our",
    "their", "these", "those", "each", "more", "most", "only", "even", "off",
}


def extract_middle_frame(video_path):
    cap = cv2.VideoCapture(str(video_path))
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(frame_count // 2, 0))
    ret, frame = cap.read()
    cap.release()
    if not ret:
        return None
    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))


def embed_image(image, model, processor, device):
    inputs = processor(images=image, return_tensors="pt").to(device)
    with torch.no_grad():
        feats = model.get_image_features(**inputs)
        if not isinstance(feats, torch.Tensor):
            feats = feats.pooler_output
        feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy()[0]


def embed_texts(texts, model, processor, device):
    inputs = processor(
        text=texts, return_tensors="pt", padding=True, truncation=True, max_length=77
    ).to(device)
    with torch.no_grad():
        feats = model.get_text_features(**inputs)
        if not isinstance(feats, torch.Tensor):
            feats = feats.pooler_output
        feats = feats / feats.norm(dim=-1, keepdim=True)
    return feats.cpu().numpy()


def build_vocabulary(beats, top_n=VOCAB_SIZE):
    counts = Counter()
    for beat in beats:
        text = beat["description"] + " " + " ".join(c["query_used"] for c in beat["candidates"][:1])
        for token in re.findall(r"[a-z]+", text.lower()):
            if token not in STOPWORDS and len(token) > 2:
                counts[token] += 1
    return [word for word, _ in counts.most_common(top_n)]


def tag_shots(shot_ids, vocabulary, model, processor, device):
    vocab_embeddings = embed_texts(vocabulary, model, processor, device)
    tags = {}
    for shot_id in shot_ids:
        frame = extract_middle_frame(resolve_clip_path(f"{shot_id}.mp4"))
        if frame is None:
            tags[shot_id] = []
            continue
        emb = embed_image(frame, model, processor, device)
        sims = vocab_embeddings @ emb
        top_idx = np.argsort(sims)[::-1][:TAGS_PER_SHOT]
        tags[shot_id] = [vocabulary[i] for i in top_idx]
    return tags


def build_prompt(narrative, beats, shot_tags):
    lines = [
        f"Narrative: {narrative}",
        "",
        "For each beat below, pick ONE shot_id from its candidate list that best fits the beat AND flows "
        "coherently with the shots picked for neighboring beats (avoid jarring visual jumps, avoid picking "
        "the same shot for multiple beats unless no alternative fits, prefer a consistent visual thread "
        "across the whole sequence).",
        "",
    ]
    for beat in beats:
        lines.append(f"Beat {beat['beat_id']} ({beat['mood']}): {beat['description']}")
        for c in beat["candidates"]:
            tags = ", ".join(shot_tags.get(c["shot_id"], []))
            lines.append(f"  - shot_id={c['shot_id']} tags=[{tags}] similarity_score={c['score']} duration={c['duration_sec']}s")
        lines.append("")
    lines.append(
        'Return only valid JSON: {"choices": [{"beat_id": 1, "shot_id": "...", "reason": "..."}, ...]} '
        "with one entry per beat, in beat_id order."
    )
    return "\n".join(lines)


def main():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading CLIP ({CLIP_MODEL_NAME}) on {device}...")
    model = CLIPModel.from_pretrained(CLIP_MODEL_NAME).to(device)
    processor = CLIPProcessor.from_pretrained(CLIP_MODEL_NAME)
    model.eval()

    with open(CANDIDATES_JSON) as f:
        data = json.load(f)
    narrative = data["narrative"]
    beats = data["beats"]

    # build_timeline.py drops any candidate shorter than MIN_SHOT_DURATION, so
    # filter those out here too -- otherwise the LLM can pick a shot for a
    # coherence reason that then gets silently swapped for something else
    # downstream, with no rationale attached to the swap.
    for beat in beats:
        eligible = [c for c in beat["candidates"] if c["duration_sec"] >= MIN_SHOT_DURATION]
        if eligible:
            beat["candidates"] = eligible

    all_shot_ids = sorted({c["shot_id"] for beat in beats for c in beat["candidates"]})
    print(f"Tagging {len(all_shot_ids)} unique candidate shots...")
    vocabulary = build_vocabulary(beats)
    shot_tags = tag_shots(all_shot_ids, vocabulary, model, processor, device)

    prompt = build_prompt(narrative, beats, shot_tags)
    print("\nAsking LLM to pick a coherent shot per beat...")
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": "You are a video editor assistant choosing shots for narrative coherence."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    result = json.loads(response.choices[0].message.content)
    choices = {c["beat_id"]: c for c in result["choices"]}

    for beat in beats:
        choice = choices.get(beat["beat_id"])
        if choice is None or "shot_id" not in choice:
            print(f"Beat {beat['beat_id']}: no valid LLM choice returned, keeping original top candidate")
            continue

        chosen_id = str(choice["shot_id"])
        candidates = beat["candidates"]
        match_idx = next((i for i, c in enumerate(candidates) if str(c["shot_id"]) == chosen_id), None)
        if match_idx is None:
            print(f"Beat {beat['beat_id']}: LLM picked unknown shot_id {chosen_id}, keeping original top candidate")
            continue

        chosen = candidates.pop(match_idx)
        candidates.insert(0, chosen)
        print(f"Beat {beat['beat_id']}: chose {chosen_id}.mp4 — {choice.get('reason', '')}")

    with open(CANDIDATES_JSON, "w") as f:
        json.dump({"narrative": narrative, "beats": beats}, f, indent=2)

    print(f"\nSaved coherence-reranked candidates to {CANDIDATES_JSON}")


if __name__ == "__main__":
    main()
