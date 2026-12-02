import os
from datetime import date

from openai import OpenAI

from src.db import get_relevant_chunks
from src.utils import is_smalltalk, is_task_question, load_prompt

client = OpenAI()

CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-4.1-mini")
EMBED_MODEL = "text-embedding-3-small"
TOP_K = 8
RELEVANCE_THRESHOLD = float(os.getenv("RELEVANCE_THRESHOLD", "0.25"))  # tune for your vault

SMALLTALK_RESPONSE = "Hi! Ask me anything about what's in your notes."
TASK_RESPONSE = ("I only look things up in your notes. Try asking what you wrote, "
                 "decided, or learned about something.")
NOT_FOUND_RESPONSE = "I couldn't find anything about that in your notes."

INTENT_CLASSIFIER_PROMPT = load_prompt("intent_classifier_prompt.txt")


def system_prompt() -> str:
    # Built per call so "today" stays correct in a long-running app.
    return load_prompt("system_prompt.txt", {"{today}": date.today().strftime("%B %d, %Y")})


def format_context(rows: list) -> str:
    blocks = []
    for row in rows:
        tags = f" tags: {', '.join('#' + t for t in row['tags'])}" if row["tags"] else ""
        blocks.append(f"### [[{row['title']}]] — {row['date']}{tags}\n{row['chunk']}")
    return "\n\n".join(blocks)


def ask(question: str, chat_history: list = None) -> dict:
    """Returns {"answer": str, "sources": list[dict]}."""
    chat_history = chat_history or []
    previous_question = next(
        (m["content"] for m in reversed(chat_history) if m["role"] == "user"), "")

    if is_smalltalk(question):
        return {"answer": SMALLTALK_RESPONSE, "sources": []}

    if is_task_question(question, INTENT_CLASSIFIER_PROMPT, previous_question, CHAT_MODEL):
        return {"answer": TASK_RESPONSE, "sources": []}

    # Include the previous question so follow-ups like "and after that?" still retrieve well.
    search_text = f"{previous_question}\n{question}" if previous_question else question
    q_embedding = client.embeddings.create(model=EMBED_MODEL, input=search_text).data[0].embedding

    rows = [r for r in get_relevant_chunks(q_embedding, TOP_K) if r["similarity"] >= RELEVANCE_THRESHOLD]
    if not rows:
        return {"answer": NOT_FOUND_RESPONSE, "sources": []}

    rows.sort(key=lambda r: r["date"] or date.min, reverse=True)  # newest notes first

    messages = [
        {"role": "system", "content": system_prompt()},
        *[{"role": m["role"], "content": m["content"]} for m in chat_history[-4:]],
        {"role": "user", "content": f"Notes:\n{format_context(rows)}\n\nQuestion:\n{question}"},
    ]
    response = client.chat.completions.create(model=CHAT_MODEL, messages=messages, max_tokens=500)
    return {"answer": response.choices[0].message.content, "sources": rows}
