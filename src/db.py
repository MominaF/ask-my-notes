import os

import numpy as np
import psycopg2
from dotenv import load_dotenv
from pgvector.psycopg2 import register_vector

load_dotenv()

TABLE = "note_chunks"
_conn = None


def get_conn():
    """Open one shared connection on first use (so importing this file never needs a DB)."""
    global _conn
    if _conn is None or _conn.closed:
        _conn = psycopg2.connect(
            host=os.getenv("POSTGRES_HOST"),
            port=os.getenv("POSTGRES_PORT", "5432"),
            database=os.getenv("POSTGRES_DB"),
            user=os.getenv("POSTGRES_USER"),
            password=os.getenv("POSTGRES_PASSWORD"),
            sslmode=os.getenv("POSTGRES_SSLMODE", "prefer"),  # Supabase: set to "require"
        )
        _conn.autocommit = True
        with _conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(_conn)
    return _conn


def create_table() -> None:
    with get_conn().cursor() as cur:
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS {TABLE} (
                id bigserial PRIMARY KEY,
                note_path text NOT NULL,
                note_title text NOT NULL,
                note_date date,
                tags text[] DEFAULT '{{}}',
                content_hash text NOT NULL,
                chunk text NOT NULL,
                embedding vector(1536)
            )
        """)
        cur.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_path_idx ON {TABLE} (note_path)")


def get_indexed_hashes() -> dict:
    """{note_path: content_hash} for every note already in the DB."""
    with get_conn().cursor() as cur:
        cur.execute(f"SELECT DISTINCT note_path, content_hash FROM {TABLE}")
        return dict(cur.fetchall())


def delete_note(note_path: str) -> None:
    with get_conn().cursor() as cur:
        cur.execute(f"DELETE FROM {TABLE} WHERE note_path = %s", (note_path,))


def insert_chunks(note, chunks: list, embeddings: list) -> None:
    with get_conn().cursor() as cur:
        for chunk, emb in zip(chunks, embeddings):
            cur.execute(
                f"""INSERT INTO {TABLE}
                    (note_path, note_title, note_date, tags, content_hash, chunk, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (note.path, note.title, note.note_date, note.tags,
                 note.content_hash, chunk, np.array(emb)),
            )


def get_relevant_chunks(embedding: list, limit: int = 8) -> list[dict]:
    with get_conn().cursor() as cur:
        cur.execute(
            f"""
            SELECT note_path, note_title, note_date, tags, chunk,
                   1 - (embedding <=> %s) AS similarity
            FROM {TABLE}
            ORDER BY embedding <=> %s
            LIMIT %s
            """,
            (np.array(embedding), np.array(embedding), limit),
        )
        cols = ["path", "title", "date", "tags", "chunk", "similarity"]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
