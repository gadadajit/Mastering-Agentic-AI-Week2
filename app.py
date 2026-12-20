"""Streamlit chat UI for querying PDF documents in Pinecone."""
import os
from pathlib import Path
import sqlite3
from urllib.parse import urlparse

import streamlit as st
from dotenv import load_dotenv
from openai import APIError, OpenAI
from pinecone import Pinecone, PineconeException

from ingest import OPENROUTER_BASE_URL, connect
from query import DEFAULT_CHAT_MODEL, answer_question, build_metadata_filter


load_dotenv(Path(__file__).with_name(".env"))

st.set_page_config(
    page_title="Financial Report Assistant",
    page_icon="📊",
    layout="wide",
)
st.markdown(
    """
    <style>
    [data-testid="stAppViewContainer"] {
        background: linear-gradient(180deg, #f8faff 0%, #f3f6fb 100%);
    }
    [data-testid="stHeader"] {
        background: rgba(248, 250, 255, 0.88);
    }
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #f1f6ff 0%, #f5fbf8 100%);
        border-right: 1px solid #dfe8f3;
    }
    [data-testid="stSidebar"] .block-container {
        padding-top: 1.8rem;
    }
    .main .block-container {
        max-width: 1120px;
        padding: 2rem 2rem 7rem;
    }
    h1 {
        color: #17243a;
        letter-spacing: -0.035em;
        font-size: 2.45rem !important;
        margin-bottom: 0.15rem !important;
    }
    h2, h3 {
        color: #1d2b42;
        letter-spacing: -0.02em;
    }
    .eyebrow {
        color: #3e6fb1;
        font-size: 0.72rem;
        font-weight: 750;
        letter-spacing: 0.14em;
        margin-bottom: 0.35rem;
        text-transform: uppercase;
    }
    .subtitle {
        color: #64748b;
        font-size: 1.04rem;
        margin: 0.15rem 0 1.2rem;
    }
    .welcome-copy {
        color: #64748b;
        margin-top: -0.35rem;
    }
    .feature-pills {
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem;
        margin: 0.9rem 0 1.5rem;
    }
    .feature-pill {
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 650;
        padding: 0.38rem 0.72rem;
    }
    .pill-blue {
        background: #e7f0ff;
        color: #315d99;
    }
    .pill-green {
        background: #e7f7ef;
        color: #287252;
    }
    .pill-purple {
        background: #f0ecff;
        color: #624d9a;
    }
    [data-testid="stVerticalBlockBorderWrapper"] {
        background: linear-gradient(135deg, #ffffff 0%, #f2f7ff 62%, #f0fbf6 100%);
        border-color: #dce8f4;
        border-radius: 20px;
        box-shadow: 0 8px 24px rgba(35, 54, 84, 0.055);
    }
    [data-testid="stChatMessage"] {
        background: #ffffff;
        border: 1px solid #e5eaf2;
        border-radius: 18px;
        box-shadow: 0 5px 18px rgba(35, 54, 84, 0.045);
        padding: 0.9rem 1rem;
    }
    [data-testid="stChatInput"] {
        background: #ffffff;
        border: 1px solid #d6e4f3;
        border-radius: 16px;
        box-shadow: 0 8px 26px rgba(54, 104, 184, 0.11);
    }
    [data-testid="stChatInput"]:focus-within {
        border-color: #78a5dc;
        box-shadow: 0 0 0 3px rgba(76, 132, 203, 0.12);
    }
    [data-testid="stChatInput"] textarea {
        background: transparent;
    }
    .stButton > button {
        background: linear-gradient(135deg, #ffffff 0%, #f0f6ff 100%);
        color: #294d79;
        border-radius: 12px;
        border-color: #d5e3f3;
        font-weight: 600;
        min-height: 2.7rem;
        transition: background 120ms ease, border-color 120ms ease, transform 120ms ease;
    }
    .stButton > button:hover {
        background: linear-gradient(135deg, #edf5ff 0%, #e8f8f1 100%);
        border-color: #7da4d7;
        transform: translateY(-1px);
    }
    [data-testid="stExpander"] {
        background: rgba(255, 255, 255, 0.74);
        border: 1px solid #e4eaf3;
        border-radius: 14px;
    }
    .sidebar-note {
        background: linear-gradient(135deg, #eaf2ff 0%, #eaf8f1 100%);
        border: 1px solid #d8e8f1;
        border-left: 4px solid #63a6a0;
        border-radius: 12px;
        color: #53657d;
        font-size: 0.82rem;
        line-height: 1.45;
        padding: 0.75rem 0.85rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_index():
    api_key = os.getenv("PINECONE_API_KEY")
    if not api_key:
        raise ValueError("Set PINECONE_API_KEY in .env.")
    name = os.getenv("PINECONE_INDEX", "company-reports")
    return connect(Pinecone(api_key=api_key), name, create=False)


@st.cache_resource
def get_chat_client():
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError("Set OPENROUTER_API_KEY in .env.")
    return OpenAI(api_key=api_key, base_url=OPENROUTER_BASE_URL)


def render_sources(sources, key_prefix="sources"):
    if not sources:
        return
    with st.expander(f"Sources · {len(sources)}", expanded=False):
        for number, source in enumerate(sources, 1):
            with st.container(border=True):
                source_col, score_col = st.columns([5, 1])
                with source_col:
                    st.markdown(f"**[{number}] {source['source']}**")
                    st.caption(
                        f"Page {source['page']} · Chunk {source['chunk']}"
                    )
                with score_col:
                    st.caption(f"Score {source['score']:.4f}")
                source_url = source.get("source_url")
                if source_url:
                    parsed_url = urlparse(source_url)
                    if parsed_url.scheme == "https" and parsed_url.netloc:
                        st.link_button(
                            "Open original source",
                            source_url,
                            key=f"{key_prefix}-source-link-{number}",
                        )


if "messages" not in st.session_state:
    st.session_state.messages = []

with st.sidebar:
    st.markdown("### ⚙️ Search settings")
    st.caption("Choose how the assistant finds supporting passages.")
    search_mode = st.selectbox(
        "Search mode",
        ["hybrid", "dense", "bm25"],
        format_func={
            "hybrid": "🔀 Hybrid · semantic + keyword",
            "dense": "🧠 Dense · semantic",
            "bm25": "🔎 BM25 · keyword",
        }.__getitem__,
        help="Hybrid combines semantic search with BM25 keyword search.",
    )
    top_k = st.slider(
        "Source passages",
        min_value=1,
        max_value=10,
        value=5,
        help="How many passages to use when answering.",
    )

    filter_keys = (
        "filter_company",
        "filter_ticker",
        "filter_fiscal_year",
        "filter_fiscal_quarter",
        "filter_period_end",
    )
    if st.button("Reset filters", use_container_width=True):
        for key in filter_keys:
            st.session_state[key] = "Any" if key == "filter_fiscal_quarter" else ""
        st.rerun()

    with st.expander("Narrow by report metadata"):
        st.caption("Filters are exact matches against indexed metadata.")
        company_filter = st.text_input(
            "Company", placeholder="Any", key="filter_company"
        )
        ticker_filter = st.text_input(
            "Ticker", placeholder="Any", key="filter_ticker"
        )
        fiscal_year_filter = st.text_input(
            "Fiscal year", placeholder="Any", key="filter_fiscal_year"
        )
        fiscal_quarter_choice = st.selectbox(
            "Fiscal quarter",
            ["Any", 1, 2, 3, 4],
            key="filter_fiscal_quarter",
        )
        period_end_filter = st.text_input(
            "Period end", placeholder="YYYY-MM-DD or Any",
            key="filter_period_end",
        )

    st.markdown(
        "<div class='sidebar-note'>Hybrid search needs the local BM25 index "
        "to be populated. Choose Dense mode if you only want Pinecone semantic "
        "search.</div>",
        unsafe_allow_html=True,
    )
    st.divider()
    if st.button("Clear conversation", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

st.markdown("<div class='eyebrow'>FINANCIAL DOCUMENTS</div>", unsafe_allow_html=True)
st.title("📊 Financial Report Assistant")
st.markdown(
    "<p class='subtitle'>Ask questions across earnings releases and financial reports. "
    "Answers include source passages so you can verify the details.</p>",
    unsafe_allow_html=True,
)
st.markdown(
    "<div class='feature-pills'>"
    "<span class='feature-pill pill-blue'>🔀 Hybrid search</span>"
    "<span class='feature-pill pill-green'>✅ Source-cited answers</span>"
    "<span class='feature-pill pill-purple'>🏷️ Report filters</span>"
    "</div>",
    unsafe_allow_html=True,
)

has_active_filters = any(
    st.session_state.get(key, "").strip()
    for key in ("filter_company", "filter_ticker", "filter_fiscal_year", "filter_period_end")
) or st.session_state.get("filter_fiscal_quarter", "Any") != "Any"

if not st.session_state.messages and not has_active_filters:
    with st.container(border=True):
        st.subheader("What would you like to explore?")
        st.markdown(
            "<p class='welcome-copy'>Try a suggested question, or ask your own "
            "about revenue, earnings, or business segments.</p>",
            unsafe_allow_html=True,
        )
        suggestions = [
            (
                "📈 Microsoft · FY2025 Q4",
                "What were Microsoft's revenue and net income for FY2025 Q4?",
            ),
            (
                "🚀 NVIDIA · FY2025 Q4",
                "What was NVIDIA's Data Center revenue for FY2025 Q4?",
            ),
            (
                "🔎 Compare companies",
                "Compare Microsoft and NVIDIA's revenue for FY2025 Q4.",
            ),
        ]
        suggestion_cols = st.columns(len(suggestions))
        for column, (label, prompt) in zip(suggestion_cols, suggestions):
            if column.button(label, use_container_width=True):
                st.session_state["pending_question"] = prompt

for message_index, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        render_sources(message.get("sources", []), f"history-{message_index}")

question = st.chat_input(
    "Ask about revenue, net income, segments, or a specific reporting period"
)
if not question:
    question = st.session_state.pop("pending_question", None)

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        try:
            with st.spinner("Searching reports and preparing an answer..."):
                index = get_index()
                client = get_chat_client()
                model = os.getenv("OPENROUTER_CHAT_MODEL") or DEFAULT_CHAT_MODEL
                metadata_filter = build_metadata_filter(
                    company=company_filter,
                    ticker=ticker_filter,
                    fiscal_year=fiscal_year_filter,
                    fiscal_quarter=(
                        None if fiscal_quarter_choice == "Any"
                        else fiscal_quarter_choice
                    ),
                    period_end=period_end_filter,
                )
                answer, results = answer_question(
                    question,
                    index,
                    os.getenv("PINECONE_NAMESPACE", "reports"),
                    client,
                    model,
                    top_k,
                    metadata_filter,
                    search_mode,
                    os.getenv("PINECONE_INDEX", "company-reports"),
                )
            if not results:
                answer = "I couldn't find matching passages. Try another question or widen the report filters."
            sources = [
                {
                    "source": doc.metadata.get("source", "unknown"),
                    "source_url": doc.metadata.get("source_url"),
                    "page": doc.metadata.get("page", "unknown"),
                    "chunk": doc.metadata.get("chunk", "unknown"),
                    "score": score,
                }
                for doc, score in results
            ]
            st.markdown(answer)
            render_sources(sources, f"turn-{len(st.session_state.messages)}")
            st.session_state.messages.append(
                {"role": "assistant", "content": answer, "sources": sources}
            )
        except (
            APIError, PineconeException, OSError, RuntimeError, ValueError, sqlite3.Error
        ) as exc:
            error = f"Request failed: {exc}"
            st.error(error)
            st.session_state.messages.append(
                {"role": "assistant", "content": error, "sources": []}
            )
