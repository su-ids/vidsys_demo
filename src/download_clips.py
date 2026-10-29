import requests
import csv
import os
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv()
API_KEY = os.getenv("PEXELS_API_KEY")

if not API_KEY:
    raise ValueError("PEXELS_API_KEY not found in .env file")

OUTPUT_DIR = Path(__file__).parent.parent / "data" / "clips_raw"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

CSV_PATH = OUTPUT_DIR / "metadata.csv"

QUERIES = ["city street", "nature landscape", "crowd people", "office indoor",
           "sunrise sunset", "traffic cars", "park outdoor", "rain weather",
           "person walking"]

TARGET_CLIPS = 200

def search_pexels(query, per_page=30, page=1):
    response = requests.get(
        "https://api.pexels.com/videos/search",
        headers={"Authorization": API_KEY},
        params={"query": query, "per_page": per_page, "page": page}
    )
    if response.status_code != 200:
        print(f"Error {response.status_code} for query '{query}'")
        return []
    return response.json().get("videos", [])

def pick_best_file(video_files):
    candidates = [f for f in video_files if f.get("file_size", 0) < 80 * 1024 * 1024]
    if not candidates:
        return None
    return max(candidates, key=lambda f: f.get("file_size", 0))

def main():
    downloaded = 0
    seen_ids = set()

    with open(CSV_PATH, "w", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=[
            "filename", "source_id", "source_url", "license", "download_date", "duration", "query"
        ])
        writer.writeheader()

        for query in QUERIES:
            if downloaded >= TARGET_CLIPS:
                break

            print(f"\nSearching: '{query}'")
            videos = search_pexels(query, per_page=30)

            for video in tqdm(videos, desc=f"  Downloading"):
                if downloaded >= TARGET_CLIPS:
                    break

                vid_id = video["id"]
                if vid_id in seen_ids:
                    continue
                seen_ids.add(vid_id)

                best_file = pick_best_file(video.get("video_files", []))
                if not best_file:
                    continue

                filename = f"pexels_{downloaded:03d}.mp4"
                local_path = OUTPUT_DIR / filename

                try:
                    r = requests.get(best_file["link"], timeout=30)
                    r.raise_for_status()
                    with open(local_path, "wb") as f:
                        f.write(r.content)
                except Exception as e:
                    print(f"  Failed {filename}: {e}")
                    continue

                writer.writerow({
                    "filename": filename,
                    "source_id": vid_id,
                    "source_url": f"https://www.pexels.com/video/{vid_id}/",
                    "license": "Pexels License",
                    "download_date": datetime.now().isoformat(),
                    "duration": video.get("duration", ""),
                    "query": query
                })
                csv_file.flush()
                downloaded += 1

    print(f"\nDone. Downloaded {downloaded} clips to {OUTPUT_DIR}")
    print(f"Metadata saved to {CSV_PATH}")

if __name__ == "__main__":
    main()
