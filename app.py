import time

import streamlit as st

from src.chatbot import ask

RATE_LIMIT_REQUESTS = 10
RATE_LIMIT_WINDOW_SECS = 60

st.set_page_config(page_title="Ask My Notes", page_icon="🗒️")
st.title("Ask My Notes")
st.caption("Questions answered from your Obsidian vault.")

if "messages" not in st.session_state:
    st.session_state.messages = []
if "request_timestamps" not in st.session_state:
    st.session_state.request_timestamps = []


def show_sources(sources: list) -> None:
    if not sources:
        return
    with st.expander(f"Sources ({len(sources)})"):
        for s in sources:
            st.markdown(f"**{s['title']}** · {s['date']} · `{s['path']}` · match {s['similarity']:.2f}")
            st.caption(s["chunk"][:300] + ("…" if len(s["chunk"]) > 300 else ""))


with st.sidebar:
    st.header("Vault")
    if st.button("Re-index notes"):
        from src.ingest import run
        with st.spinner("Indexing changed notes…"):
            stats = run()
        st.success(f"{stats['added']} added, {stats['updated']} updated, "
                   f"{stats['removed']} removed, {stats['unchanged']} unchanged")
    if st.button("Clear chat"):
        st.session_state.messages = []
        st.rerun()

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.write(msg["content"])
        show_sources(msg.get("sources", []))

question = st.chat_input("What do you want to find in your notes?")

if question:
    now = time.time()
    st.session_state.request_timestamps = [
        t for t in st.session_state.request_timestamps if now - t < RATE_LIMIT_WINDOW_SECS
    ]
    if len(st.session_state.request_timestamps) >= RATE_LIMIT_REQUESTS:
        st.warning("Too many requests. Please wait a moment before asking again.")
        st.stop()
    st.session_state.request_timestamps.append(now)

    with st.chat_message("user"):
        st.write(question)

    with st.chat_message("assistant"):
        with st.spinner("Searching your notes…"):
            result = ask(question, chat_history=st.session_state.messages)
        st.write(result["answer"])
        show_sources(result["sources"])

    st.session_state.messages.append({"role": "user", "content": question})
    st.session_state.messages.append(
        {"role": "assistant", "content": result["answer"], "sources": result["sources"]})
