# Ask My Notes

A Retrieval-Augmented Generation (RAG) chatbot that answers questions from your own Obsidian vault, like "What did I decide about the move?" or "What have I written about Rust this year?". Every answer cites the notes it came from as `[[Note Title]]`.

Built with OpenAI embeddings, Postgres + pgvector for similarity search, and Streamlit for the UI.

## How it works

1. **Ingest** (`src/ingest.py`): walks the vault, reads frontmatter, dates and tags, flattens `[[wikilinks]]`, splits each note by heading into chunks, embeds them in batches, and stores them in pgvector. Re-runs are incremental: only new or edited notes are re-embedded (tracked by content hash), and deleted notes are removed.
2. **Filter** (`src/utils.py`): a regex catches small talk, and a GPT judge (`max_tokens=5`) labels each question `RECALL` or `TASK`. Requests to write new content (code, emails, math) are turned away before they reach the DB.
3. **Query** (`src/chatbot.py`): embeds the question (plus the previous one, so follow-ups work), retrieves the top 8 chunks, drops weak matches below a similarity threshold, sorts what's left newest first, and sends it to GPT with today's date.
4. **UI** (`app.py`): Streamlit chat with a sources panel under each answer and a **Re-index notes** button.

## Project structure

```
ask-my-notes/
├── app.py                            # Streamlit entry point
├── prompts/
│   ├── system_prompt.txt             # Persona, citation and accuracy rules
│   └── intent_classifier_prompt.txt  # RECALL vs TASK judge
├── src/
│   ├── vault.py                      # Obsidian parsing + heading-aware chunking
│   ├── ingest.py                     # Incremental indexing
│   ├── chatbot.py                    # Core RAG orchestration
│   ├── db.py                         # pgvector table + queries
│   └── utils.py                      # Prompt loading, filters
├── requirements.txt
└── .env.example
```

## Setup

### 1. Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # then fill it in
```

### 2. Start a database

**Local (Docker):**

```bash
docker run -d --name notes-db -p 5432:5432 -e POSTGRES_PASSWORD=postgres pgvector/pgvector:pg16
```

**Or Supabase:** put your project's host and credentials in `.env` and set `POSTGRES_SSLMODE=require`. `POSTGRES_HOST` must be the bare hostname, not a `postgresql://` URL.

The ingest script creates the `vector` extension and the `note_chunks` table for you.

### 3. Index your vault

```bash
python -m src.ingest          # incremental
python -m src.ingest --full   # wipe and rebuild
```

### 4. Run

```bash
streamlit run app.py
```

Open http://localhost:8501.

## How it reads Obsidian

| Obsidian feature | What happens |
|---|---|
| YAML frontmatter | Removed from text; `date`/`created` and `tags` are kept as metadata |
| Daily notes (`2025-03-04.md`) | Date taken from the file name |
| Notes with no date | Falls back to the file's modified time |
| `#tags` | Collected (frontmatter + inline, ignoring code blocks) |
| `[[Link]]`, `[[Link\|alias]]`, `[[Note#Heading]]` | Flattened to readable text |
| `![[image.png]]` | Removed; `![[Other Note]]` becomes a short reference |
| `%% comments %%` | Removed |
| `.obsidian/`, `.trash/`, hidden folders | Skipped |
| Folders in `VAULT_EXCLUDE` | Skipped, never sent to OpenAI |

## Design decisions

- **RECALL/TASK classifier instead of on/off-topic.** In a notes app almost any topic could be in your notes, so the judge blocks *generation* requests rather than topics. The similarity threshold handles "not in your notes".
- **Heading-aware chunks.** Each chunk is prefixed with `[Note Title > Heading]` so it still makes sense when retrieved alone.
- **Newest first + today's date in the prompt.** Lets the model answer "what's my current plan?" when your notes changed their mind over time.
- **Incremental ingest.** Content hashes mean re-indexing a large vault only costs embeddings for what changed.
- **`RELEVANCE_THRESHOLD` (default 0.25).** Tune it for your vault. Ask a few questions and check the match scores in the Sources panel.

## Privacy

The chunks retrieved for each question, and every note you index, are sent to OpenAI. Put anything you don't want to send in a folder listed in `VAULT_EXCLUDE`. This app has no login. Run it locally and don't deploy it publicly, because anyone with the URL could query your notes.
