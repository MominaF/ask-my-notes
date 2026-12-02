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

### Requirements

- **Python 3.9 or newer.** Older versions fail on the type hints used in the code. Check with `python3 --version`.
- **An OpenAI API key with billing set up.** Create one at https://platform.openai.com/api-keys and add credit under Settings → Billing. API usage is billed separately from ChatGPT Plus. Indexing a few hundred notes and asking questions usually costs cents.
- **Postgres with pgvector**, either local Docker or Supabase (see step 2).

This is a local, single-user app: each person runs their own copy with their own key, database and vault. Don't point two vaults at the same database, or each will see the other's notes.

> **Before you index, read [Privacy](#privacy).** Every indexed note is sent to OpenAI, and any password or key in your notes can be read back through the chat.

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

- **What goes to OpenAI:** the full text of every note you index (to build embeddings), plus the chunks retrieved for each question.
- **Anything in the index can be read back through the chat.** If a note contains a password or API key, asking about that note will return it verbatim. Keep credentials in a password manager, not your vault.
- **Keep sensitive notes out** by listing their folders in `VAULT_EXCLUDE` in `.env`, e.g. `VAULT_EXCLUDE=Private,Templates,Finance`. Excluded folders are never read or sent anywhere. If you exclude a folder after indexing, run `python -m src.ingest` again and its notes are removed from the database.
- **No login.** Run the app locally and don't deploy it publicly, because anyone with the URL could query your notes.

## Limitations

- Only `.md` files are indexed. PDFs, images, Canvas files and text inside attachments are ignored.
- Very broad questions ("what do I have notes about?") often find nothing, because retrieval matches questions against specific passages. Ask about a topic, person, project or decision instead.
