import csv
import json
from pathlib import Path
from scenedetect import open_video, SceneManager
from scenedetect.detectors import ContentDetector
from tqdm import tqdm

CLIPS_DIR = Path(__file__).parent.parent / "data" / "clips_raw"
SHOTS_DIR = Path(__file__).parent.parent / "data" / "shots"
SHOTS_DIR.mkdir(parents=True, exist_ok=True)

SHOTS_CSV = SHOTS_DIR / "shots.csv"
THRESHOLD = 27.0  # higher = fewer cuts, lower = more cuts


def detect_shots(video_path):
    video = open_video(str(video_path))
    scene_manager = SceneManager()
    scene_manager.add_detector(ContentDetector(threshold=THRESHOLD))
    scene_manager.detect_scenes(video)
    scenes = scene_manager.get_scene_list()
    fps = video.frame_rate

    shots = []
    for i, (start, end) in enumerate(scenes):
        shots.append({
            "start_sec": round(start.seconds, 3),
            "end_sec": round(end.seconds, 3),
            "duration_sec": round(end.seconds - start.seconds, 3),
            "start_frame": start.frame_num,
            "end_frame": end.frame_num,
            "fps": float(fps),
        })

    # if no scene cuts detected, treat the whole clip as one shot
    if not shots:
        cap_dur = video.duration.seconds
        shots.append({
            "start_sec": 0.0,
            "end_sec": round(cap_dur, 3),
            "duration_sec": round(cap_dur, 3),
            "start_frame": 0,
            "end_frame": int(cap_dur * fps),
            "fps": float(fps),
        })

    return shots


def main():
    clip_files = sorted(CLIPS_DIR.glob("pexels_*.mp4"))
    print(f"Found {len(clip_files)} clips. Detecting shots...")

    all_shots = []
    shot_id = 0

    with open(SHOTS_CSV, "w", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=[
            "shot_id", "source_file", "start_sec", "end_sec",
            "duration_sec", "start_frame", "end_frame", "fps"
        ])
        writer.writeheader()

        for clip_path in tqdm(clip_files, desc="Segmenting"):
            try:
                shots = detect_shots(clip_path)
            except Exception as e:
                print(f"  Skipped {clip_path.name}: {e}")
                continue

            for shot in shots:
                row = {
                    "shot_id": f"shot_{shot_id:05d}",
                    "source_file": clip_path.name,
                    **shot
                }
                writer.writerow(row)
                all_shots.append(row)
                shot_id += 1

        csv_file.flush()

    # also save as JSON for easy loading later
    json_path = SHOTS_DIR / "shots.json"
    with open(json_path, "w") as f:
        json.dump(all_shots, f, indent=2)

    print(f"\nDone. {shot_id} shots from {len(clip_files)} clips.")
    print(f"Saved to {SHOTS_CSV}")


if __name__ == "__main__":
    main()
