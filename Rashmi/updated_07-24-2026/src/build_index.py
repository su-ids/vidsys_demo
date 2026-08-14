import json
import numpy as np
import faiss
import duckdb
from pathlib import Path

EMBEDDINGS_DIR = Path(__file__).parent.parent / "data" / "embeddings"
INDEX_DIR = Path(__file__).parent.parent / "data" / "index"
INDEX_DIR.mkdir(parents=True, exist_ok=True)

EMBEDDINGS_NPY = EMBEDDINGS_DIR / "embeddings.npy"
EMBEDDINGS_META = EMBEDDINGS_DIR / "embeddings_meta.json"
SHOT_TAGS_JSON = EMBEDDINGS_DIR / "shot_tags.json"
FAISS_INDEX_PATH = INDEX_DIR / "shots.faiss"
DUCKDB_PATH = INDEX_DIR / "shots.db"


def build_faiss_index(embeddings):
    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)  # inner product = cosine similarity (embeddings are normalized)
    index.add(embeddings)
    return index


def build_duckdb(meta):
    con = duckdb.connect(str(DUCKDB_PATH))
    con.execute("DROP TABLE IF EXISTS shots")
    con.execute("""
        CREATE TABLE shots (
            shot_id     VARCHAR PRIMARY KEY,
            source_file VARCHAR,
            start_sec   DOUBLE,
            end_sec     DOUBLE,
            duration_sec DOUBLE,
            faiss_idx   INTEGER
        )
    """)
    rows = [
        (m["shot_id"], m["source_file"], m["start_sec"], m["end_sec"], m["duration_sec"], i)
        for i, m in enumerate(meta)
    ]
    con.executemany("INSERT INTO shots VALUES (?, ?, ?, ?, ?, ?)", rows)
    con.close()


def build_tag_tables():
    """Load shot_tags.json (from tag_shots_clip.py) into shot_objects/
    shot_attributes. Skipped if tagging hasn't been run yet -- with_object()/
    with_attribute() just won't have anything to query in that case."""
    if not SHOT_TAGS_JSON.exists():
        print(f"  {SHOT_TAGS_JSON} not found, skipping (run tag_shots_clip.py first "
              f"if you need with_object()/with_attribute()).")
        return

    with open(SHOT_TAGS_JSON) as f:
        tags = json.load(f)

    con = duckdb.connect(str(DUCKDB_PATH))
    con.execute("DROP TABLE IF EXISTS shot_objects")
    con.execute("""
        CREATE TABLE shot_objects (
            shot_id VARCHAR,
            object  VARCHAR,
            count   INTEGER
        )
    """)
    con.execute("DROP TABLE IF EXISTS shot_attributes")
    con.execute("""
        CREATE TABLE shot_attributes (
            shot_id   VARCHAR,
            attribute VARCHAR,
            value     VARCHAR
        )
    """)

    object_rows = []
    attribute_rows = []
    for shot_id, shot_tags in tags.items():
        # CLIP zero-shot tagging gives presence, not a real count (see
        # tag_shots_clip.py) -- every tagged object gets count=1.
        for obj in shot_tags.get("objects", []):
            object_rows.append((shot_id, obj, 1))
        for attr, value in shot_tags.get("attributes", {}).items():
            attribute_rows.append((shot_id, attr, value))

    con.executemany("INSERT INTO shot_objects VALUES (?, ?, ?)", object_rows)
    con.executemany("INSERT INTO shot_attributes VALUES (?, ?, ?)", attribute_rows)
    con.close()

    print(f"  {len(object_rows)} object tags, {len(attribute_rows)} attribute tags loaded")


def main():
    print("Loading embeddings...")
    embeddings = np.load(EMBEDDINGS_NPY)
    with open(EMBEDDINGS_META) as f:
        meta = json.load(f)

    print(f"  {len(embeddings)} embeddings, shape {embeddings.shape}")

    print("Building FAISS index...")
    index = build_faiss_index(embeddings)
    faiss.write_index(index, str(FAISS_INDEX_PATH))
    print(f"  Saved to {FAISS_INDEX_PATH}")

    print("Building DuckDB table...")
    build_duckdb(meta)
    print(f"  Saved to {DUCKDB_PATH}")

    print("\nLoading object/attribute tags (if available)...")
    build_tag_tables()

    print("\nVerifying...")
    con = duckdb.connect(str(DUCKDB_PATH))
    count = con.execute("SELECT COUNT(*) FROM shots").fetchone()[0]
    con.close()
    print(f"  DuckDB: {count} shots indexed")
    print(f"  FAISS:  {index.ntotal} vectors indexed")
    print("\nIndex ready. You can now run retrieval queries.")


if __name__ == "__main__":
    main()
