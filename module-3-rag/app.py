"""Streamlit web UI for Urpaq Assistant.

Run:  streamlit run app.py
"""
import streamlit as st

from urpaq_rag.config import get_settings
from urpaq_rag.rag import RAGPipeline

st.set_page_config(page_title="Urpaq Assistant", page_icon="🎓", layout="centered")
settings = get_settings()

TRACKS = {"Веб-разработка / Web": "web", "Game Dev (Scratch)": "gamedev", "AI-творчество / AI creativity": "ai-creativity"}
LANGS = {"Русский": "ru", "Қазақша": "kk"}
SECTION_NAMES = {
    "overview": "Overview", "goal": "Goal", "video_script": "Video script", "class_task": "In-class task",
    "test": "Test", "summary": "Summary", "homework": "Homework", "ai_tip": "AI tip",
    "mentor_meeting": "Mentor meeting", "safety": "Safety", "other": "Other",
}


@st.cache_resource(show_spinner="Loading the embedding model and connecting to Qdrant...")
def load_pipeline() -> RAGPipeline:
    return RAGPipeline(settings)


rag = load_pipeline()

# ---- sidebar: retrieval settings ----------------------------------------------
with st.sidebar:
    st.header("Settings")
    chosen_tracks = st.multiselect("Tracks", list(TRACKS), default=list(TRACKS))
    chosen_langs = st.multiselect("Materials language", list(LANGS), default=list(LANGS))
    top_k = st.slider("How many chunks to retrieve (top-k)", 1, 10, settings.top_k)
    min_score = st.slider("Minimum similarity", 0.0, 1.0, settings.min_score, 0.01,
                          help="Chunks less similar than this are ignored. Higher = stricter.")
    expand = st.toggle("Query expansion (LLM rewrites the question)", value=settings.query_expansion)
    show_debug = st.toggle("Show retrieved chunks", value=True)
    st.divider()
    st.caption(f"Vector DB: Qdrant · collection `{settings.collection}` · {rag.store.count()} chunks")
    st.caption(f"Embeddings: `{settings.embedding_model}`")
    st.caption(f"LLM: `{settings.llm_model}`")
    if st.button("Clear chat"):
        st.session_state.messages = []

tracks = [TRACKS[t] for t in chosen_tracks] or None
langs = [LANGS[lang] for lang in chosen_langs] or None

# ---- chat ----------------------------------------------------------------------
st.title("🎓 Urpaq Assistant")
st.caption("Questions about Urpaq tracks and lessons — in Russian, Kazakh or English. "
           "Answers come only from the school's track guides.")

if "messages" not in st.session_state:
    st.session_state.messages = []

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

question = st.chat_input("Сұрақ қой / Задай вопрос / Ask a question")
if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        try:
            with st.spinner("Searching the track guides..."):
                result = rag.answer(question, top_k=top_k, min_score=min_score, langs=langs,
                                    tracks=tracks, expand=expand)
        except Exception as e:  # network problems, rate limits, timeouts of the LLM provider
            st.error(f"The LLM did not answer ({type(e).__name__}). Try again in a moment, "
                     "or switch off query expansion to make one LLM call instead of two.")
            st.stop()
        st.markdown(result.answer)

        if show_debug:
            if expand:
                with st.expander("Search query after expansion"):
                    st.write(result.search_query)
            with st.expander(f"Retrieved chunks ({len(result.hits)})"):
                if not result.hits:
                    st.write("No chunk passed the similarity threshold, so the LLM was not called.")
                for i, hit in enumerate(result.hits, start=1):
                    m = hit.metadata
                    lesson = f"lesson {m.get('lesson')}: {m.get('lesson_title')}" if m.get("lesson") else "overview"
                    st.markdown(
                        f"**[{i}] {m.get('track_name')} — {lesson}**  \n"
                        f"{SECTION_NAMES.get(m.get('section_type'), m.get('section_type'))} · "
                        f"similarity `{hit.score:.3f}` · `{m.get('lang')}` · "
                        f"{m.get('source_file')} p. {m.get('page')}"
                    )
                    st.code(hit.text[:800], language="markdown")

    st.session_state.messages.append({"role": "assistant", "content": result.answer})
