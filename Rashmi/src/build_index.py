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

    print("\nVerifying...")
    con = duckdb.connect(str(DUCKDB_PATH))
    count = con.execute("SELECT COUNT(*) FROM shots").fetchone()[0]
    con.close()
    print(f"  DuckDB: {count} shots indexed")
    print(f"  FAISS:  {index.ntotal} vectors indexed")
    print("\nIndex ready. You can now run retrieval queries.")


if __name__ == "__main__":
    main()
