"""Index the vault. Safe to re-run: only new or changed notes are re-embedded.

Usage:  python -m src.ingest            (incremental)
        python -m src.ingest --full     (wipe and rebuild)
"""
import os
import sys

from dotenv import load_dotenv
from openai import OpenAI

from src import db
from src.vault import chunk_note, iter_notes

load_dotenv()

EMBED_MODEL = "text-embedding-3-small"
BATCH_SIZE = 100


def embed(client: OpenAI, texts: list) -> list:
    vectors = []
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i:i + BATCH_SIZE]
        response = client.embeddings.create(model=EMBED_MODEL, input=batch)
        vectors.extend(item.embedding for item in response.data)
    return vectors


def run(full: bool = False) -> dict:
    vault_path = os.getenv("VAULT_PATH")
    if not vault_path or not os.path.isdir(os.path.expanduser(vault_path)):
        raise SystemExit("Set VAULT_PATH in .env to your Obsidian vault folder.")
    exclude = os.getenv("VAULT_EXCLUDE", "").split(",")

    client = OpenAI()
    db.create_table()
    if full:
        with db.get_conn().cursor() as cur:
            cur.execute(f"TRUNCATE {db.TABLE}")

    indexed = db.get_indexed_hashes()
    seen = set()
    stats = {"added": 0, "updated": 0, "unchanged": 0, "removed": 0, "chunks": 0}

    for note in iter_notes(vault_path, exclude):
        seen.add(note.path)
        if indexed.get(note.path) == note.content_hash:
            stats["unchanged"] += 1
            continue
        chunks = chunk_note(note)
        try:
            vectors = embed(client, chunks)
        except Exception as e:
            print(f"Skipped {note.path}: {e}")
            continue
        db.delete_note(note.path)
        db.insert_chunks(note, chunks, vectors)
        stats["updated" if note.path in indexed else "added"] += 1
        stats["chunks"] += len(chunks)
        print(f"Indexed {note.path} ({len(chunks)} chunks)")

    for path in set(indexed) - seen:  # deleted, renamed or newly excluded notes
        db.delete_note(path)
        stats["removed"] += 1

    print(f"Done: {stats}")
    return stats


if __name__ == "__main__":
    run(full="--full" in sys.argv)
