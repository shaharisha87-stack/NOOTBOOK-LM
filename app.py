import io
import re
import uuid
from datetime import datetime
from urllib.parse import parse_qs, urlparse

import requests
import streamlit as st
from bs4 import BeautifulSoup
from docx import Document
from groq import Groq
from pypdf import PdfReader
from youtube_transcript_api import YouTubeTranscriptApi

# ---------------------------------------------------------------------------
# Page Configuration & Custom Styling
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Note AI | Grounded Research Workspace",
    page_icon="📓",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    /* Global Typography & Spacing */
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
        max-width: 1200px;
    }

    /* Header Banner */
    .note-header {
        background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
        border: 1px solid #334155;
        border-radius: 14px;
        padding: 1.25rem 1.5rem;
        margin-bottom: 1.25rem;
        color: #f8fafc;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    .note-header h1 {
        margin: 0;
        font-size: 1.65rem;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: #f8fafc;
    }
    .note-header p {
        margin: 0.25rem 0 0 0;
        font-size: 0.92rem;
        color: #94a3b8;
    }
    .model-badge {
        background-color: rgba(56, 189, 248, 0.15);
        color: #38bdf8;
        border: 1px solid rgba(56, 189, 248, 0.35);
        padding: 0.35rem 0.75rem;
        border-radius: 999px;
        font-size: 0.8rem;
        font-weight: 600;
        white-space: nowrap;
    }

    /* Source Cards */
    .source-card {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 10px;
        padding: 0.9rem 1.1rem;
        margin-bottom: 0.75rem;
    }
    .source-badge {
        display: inline-block;
        padding: 0.15rem 0.55rem;
        border-radius: 6px;
        font-size: 0.72rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        margin-right: 0.5rem;
        background-color: #334155;
        color: #e2e8f0;
    }

    /* Studio & Guide Output Containers */
    .studio-card {
        background-color: #0f172a;
        border: 1px solid #334155;
        border-radius: 12px;
        padding: 1.4rem;
        margin-top: 0.75rem;
    }

    /* Clean Tab Styling */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
        border-bottom: 1px solid #334155;
        padding-bottom: 4px;
    }
    .stTabs [data-baseweb="tab"] {
        height: 42px;
        border-radius: 8px 8px 0 0;
        padding: 0 16px;
        font-weight: 600;
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Constants & Groq Client Initialization
# ---------------------------------------------------------------------------
MODEL_ID = "openai/gpt-oss-20b"
MAX_CONTEXT_CHARS = 95_000  # Leaves comfortable headroom inside 131K token window


def get_groq_client() -> Groq:
    """Initialize Groq client strictly using Streamlit secrets."""
    api_key = st.secrets.get("GROQ_API_KEY", "").strip()
    if not api_key:
        st.error(
            "Missing `GROQ_API_KEY` in Streamlit Secrets. "
            "Please add `GROQ_API_KEY = 'gsk_...'` to `.streamlit/secrets.toml` "
            "or your Streamlit Community Cloud app settings."
        )
        st.stop()
    return Groq(api_key=api_key)


# ---------------------------------------------------------------------------
# Session State Management
# ---------------------------------------------------------------------------
def init_session_state():
    defaults = {
        "sources": [],  # List of dicts: {id, title, type, content, words, added_at, active}
        "chat_history": [],  # List of dicts: {role, content}
        "notebook_guide": None,  # Dict: {markdown, questions}
        "studio_outputs": {
            "audio_overview": None,
            "study_guide": None,
            "briefing_doc": None,
            "faq": None,
        },
        "storyboard_output": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


init_session_state()

# ---------------------------------------------------------------------------
# Multi-Source Ingestion Parsers
# ---------------------------------------------------------------------------
def add_source(title: str, source_type: str, content: str):
    clean_text = re.sub(r"\n{3,}", "\n\n", content).strip()
    if not clean_text:
        raise ValueError("Extracted content was empty.")

    existing_titles = {s["title"] for s in st.session_state.sources}
    base_title = title.strip() or f"Untitled {source_type}"
    final_title = base_title
    counter = 2
    while final_title in existing_titles:
        final_title = f"{base_title} ({counter})"
        counter += 1

    st.session_state.sources.append(
        {
            "id": str(uuid.uuid4())[:8],
            "title": final_title,
            "type": source_type,
            "content": clean_text,
            "words": len(clean_text.split()),
            "added_at": datetime.now().strftime("%H:%M"),
            "active": True,
        }
    )
    st.session_state.notebook_guide = None


def parse_pdf(file_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(file_bytes))
    pages = []
    for idx, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            pages.append(f"[Page {idx}]\n{text.strip()}")
    return "\n\n".join(pages)


def parse_docx(file_bytes: bytes) -> str:
    doc = Document(io.BytesIO(file_bytes))
    parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                parts.append(row_text)
    return "\n\n".join(parts)


def parse_web_url(url: str) -> tuple[str, str]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    page_title = soup.title.string.strip() if soup.title and soup.title.string else url
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
        tag.decompose()

    blocks = []
    for elem in soup.find_all(["h1", "h2", "h3", "p", "li"]):
        txt = elem.get_text(" ", strip=True)
        if len(txt) > 25 or elem.name in ("h1", "h2", "h3"):
            blocks.append(txt)

    return page_title[:80], "\n\n".join(blocks)


def extract_youtube_id(url: str) -> str | None:
    parsed = urlparse(url.strip())
    if parsed.hostname in ("youtu.be", "www.youtu.be"):
        return parsed.path.lstrip("/")
    if parsed.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com"):
        if parsed.path == "/watch":
            return parse_qs(parsed.query).get("v", [None])[0]
        if parsed.path.startswith(("/embed/", "/v/", "/shorts/")):
            return parsed.path.split("/")[2]
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url.strip()):
        return url.strip()
    return None


def parse_youtube_transcript(url: str) -> tuple[str, str]:
    video_id = extract_youtube_id(url)
    if not video_id:
        raise ValueError("Invalid YouTube URL or Video ID.")

    ytt_api = YouTubeTranscriptApi()
    fetched = ytt_api.fetch(video_id)

    lines = []
    for snippet in fetched:
        mins = int(snippet.start // 60)
        secs = int(snippet.start % 60)
        lines.append(f"[{mins:02d}:{secs:02d}] {snippet.text.strip()}")

    return f"YouTube ({video_id})", "\n".join(lines)


# ---------------------------------------------------------------------------
# Context Builder & Groq Inference Helpers
# ---------------------------------------------------------------------------
def get_active_sources() -> list[dict]:
    return [s for s in st.session_state.sources if s["active"]]


def build_grounded_context() -> str:
    active = get_active_sources()
    if not active:
        return ""

    per_source_budget = MAX_CONTEXT_CHARS // len(active)
    chunks = []
    for idx, src in enumerate(active, start=1):
        content = src["content"]
        if len(content) > per_source_budget:
            content = content[:per_source_budget] + "\n...[truncated for context window]..."
        chunks.append(
            f"=== SOURCE {idx}: {src['title']} (Type: {src['type']}) ===\n{content}"
        )
    return "\n\n".join(chunks)


def call_groq(
    messages: list[dict],
    temperature: float = 0.3,
    max_tokens: int = 3000,
    stream: bool = False,
):
    client = get_groq_client()
    return client.chat.completions.create(
        model=MODEL_ID,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
        stream=stream,
    )


def generate_notebook_guide():
    context = build_grounded_context()
    if not context:
        return

    prompt = f"""Analyze the following sources and create a concise NotebookLM-style Notebook Guide.
Return your response in clean Markdown with three exact sections:
### Executive Summary
(A tight, high-signal 1-paragraph synthesis of all active sources.)

### Key Themes & Takeaways
- (4 to 6 bullet points highlighting the core facts, arguments, or insights with inline source citations like [Source Title].)

### Suggested Questions
1. (Question 1)
2. (Question 2)
3. (Question 3)

SOURCES:
{context}
"""
    resp = call_groq(
        [
            {
                "role": "system",
                "content": "You are Note AI, a rigorous research assistant. Ground every statement strictly in the provided sources.",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        max_tokens=1500,
    )
    raw = resp.choices[0].message.content

    questions = re.findall(r"^\d+\.\s*(.+)$", raw, flags=re.MULTILINE)
    st.session_state.notebook_guide = {
        "markdown": raw,
        "questions": questions[:3],
    }


# ---------------------------------------------------------------------------
# Top Header
# ---------------------------------------------------------------------------
active_sources = get_active_sources()
total_words = sum(s["words"] for s in active_sources)

st.markdown(
    f"""
    <div class="note-header">
        <div>
            <h1>📓 Note AI</h1>
            <p>Source-grounded research assistant, audio studio & visual storyboarder</p>
        </div>
        <div class="model-badge">⚡ Groq • {MODEL_ID} &nbsp;|&nbsp; {len(active_sources)} Active Sources ({total_words:,} words)</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Sidebar: Multi-Source Ingestion & Active Source Toggles
# ---------------------------------------------------------------------------
with st.sidebar:
    st.subheader("➕ Add Sources")
    ingest_mode = st.radio(
        "Source Type",
        ["📄 Files (PDF / DOCX / TXT)", "🌐 Web URL", "▶️ YouTube Video", "📋 Paste Text"],
        label_visibility="collapsed",
    )

    if ingest_mode == "📄 Files (PDF / DOCX / TXT)":
        uploaded_files = st.file_uploader(
            "Upload documents",
            type=["pdf", "docx", "txt"],
            accept_multiple_files=True,
            label_visibility="collapsed",
        )
        if st.button("Ingest Uploaded Files", use_container_width=True, type="primary"):
            if not uploaded_files:
                st.warning("Select at least one file first.")
            else:
                for uf in uploaded_files:
                    try:
                        raw_bytes = uf.read()
                        ext = uf.name.rsplit(".", 1)[-1].lower()
                        if ext == "pdf":
                            text = parse_pdf(raw_bytes)
                            stype = "PDF"
                        elif ext == "docx":
                            text = parse_docx(raw_bytes)
                            stype = "DOCX"
                        else:
                            text = raw_bytes.decode("utf-8", errors="ignore")
                            stype = "TXT"
                        add_source(uf.name, stype, text)
                        st.toast(f"Added {uf.name}", icon="✅")
                    except Exception as e:
                        st.error(f"Failed to parse {uf.name}: {e}")
                st.rerun()

    elif ingest_mode == "🌐 Web URL":
        web_url = st.text_input("Article or Webpage URL", placeholder="https://example.com/article")
        if st.button("Fetch Web Page", use_container_width=True, type="primary"):
            if not web_url.strip():
                st.warning("Enter a valid URL.")
            else:
                with st.spinner("Scraping webpage..."):
                    try:
                        title, text = parse_web_url(web_url.strip())
                        add_source(title, "WEB", text)
                        st.toast(f"Added {title}", icon="🌐")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Could not fetch URL: {e}")

    elif ingest_mode == "▶️ YouTube Video":
        yt_url = st.text_input("YouTube URL or Video ID", placeholder="https://www.youtube.com/watch?v=...")
        if st.button("Fetch Transcript", use_container_width=True, type="primary"):
            if not yt_url.strip():
                st.warning("Enter a YouTube URL.")
            else:
                with st.spinner("Fetching YouTube captions..."):
                    try:
                        title, text = parse_youtube_transcript(yt_url.strip())
                        add_source(title, "YOUTUBE", text)
                        st.toast(f"Added {title}", icon="▶️")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Transcript unavailable: {e}")

    elif ingest_mode == "📋 Paste Text":
        paste_title = st.text_input("Note Title", placeholder="Meeting Notes / Research Snippet")
        paste_body = st.text_area("Content", height=140, placeholder="Paste your raw text here...")
        if st.button("Save Text Source", use_container_width=True, type="primary"):
            if not paste_body.strip():
                st.warning("Paste some text before saving.")
            else:
                try:
                    add_source(paste_title or "Pasted Note", "TEXT", paste_body)
                    st.toast("Added pasted note", icon="📋")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))

    st.divider()
    st.subheader("🗂️ Active Context")
    if not st.session_state.sources:
        st.caption("No sources added yet. Upload files, URLs, or text above to begin.")
    else:
        for idx, src in enumerate(st.session_state.sources):
            col_chk, col_lbl = st.columns([0.15, 0.85])
            with col_chk:
                toggled = st.checkbox(
                    "Active",
                    value=src["active"],
                    key=f"sidebar_chk_{src['id']}",
                    label_visibility="collapsed",
                )
                if toggled != src["active"]:
                    st.session_state.sources[idx]["active"] = toggled
                    st.session_state.notebook_guide = None
                    st.rerun()
            with col_lbl:
                st.markdown(f"**{src['title']}**  \n`{src['type']}` • {src['words']:,} words")

# ---------------------------------------------------------------------------
# Main Workspace Tabs
# ---------------------------------------------------------------------------
tab_chat, tab_studio, tab_sources, tab_video = st.tabs(
    [
        "1) 💬 Chat & Guide",
        "2) 🎙️ Studio",
        "3) 📚 Sources",
        "4) 🎬 Video Overview Script & Storyboard",
    ]
)

# ===========================================================================
# TAB 1: CHAT & GUIDE
# ===========================================================================
with tab_chat:
    if not active_sources:
        st.info(
            "👈 **Add or enable at least one source in the sidebar** to unlock the Notebook Guide and grounded Q&A."
        )
    else:
        with st.expander("🧭 Notebook Guide (Auto-Summary & Starter Questions)", expanded=True):
            col_g1, col_g2 = st.columns([0.8, 0.2])
            with col_g2:
                if st.button("🔄 Refresh Guide", use_container_width=True):
                    with st.spinner("Synthesizing sources..."):
                        generate_notebook_guide()
                        st.rerun()

            if st.session_state.notebook_guide is None:
                with st.spinner("Generating Notebook Guide from your active sources..."):
                    generate_notebook_guide()

            guide = st.session_state.notebook_guide
            if guide:
                st.markdown(guide["markdown"])
                if guide["questions"]:
                    st.caption("Click a suggested question to ask:")
                    q_cols = st.columns(len(guide["questions"]))
                    for i, q_text in enumerate(guide["questions"]):
                        if q_cols[i].button(f"💡 {q_text}", key=f"starter_q_{i}", use_container_width=True):
                            st.session_state.pending_prompt = q_text
                            st.rerun()

        st.divider()

        c_title, c_clear = st.columns([0.85, 0.15])
        with c_title:
            st.subheader("Source-Grounded Chat")
        with c_clear:
            if st.button("🗑️ Clear Chat", use_container_width=True):
                st.session_state.chat_history = []
                st.rerun()

        for msg in st.session_state.chat_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        user_prompt = st.chat_input("Ask anything about your active sources...")
        if "pending_prompt" in st.session_state and st.session_state.pending_prompt:
            user_prompt = st.session_state.pending_prompt
            del st.session_state.pending_prompt

        if user_prompt:
            st.session_state.chat_history.append({"role": "user", "content": user_prompt})
            with st.chat_message("user"):
                st.markdown(user_prompt)

            grounded_context = build_grounded_context()
            system_instruction = (
                "You are Note AI, an expert research assistant modeled after Google NotebookLM. "
                "Answer the user's question using ONLY the provided sources below. "
                "Always cite your sources inline using square brackets like [Source Title]. "
                "If the answer cannot be found in the sources, explicitly state that the provided sources "
                "do not contain that information rather than guessing.\n\n"
                f"ACTIVE SOURCES:\n{grounded_context}"
            )

            api_messages = [{"role": "system", "content": system_instruction}] + [
                {"role": m["role"], "content": m["content"]}
                for m in st.session_state.chat_history[-10:]
            ]

            with st.chat_message("assistant"):
                placeholder = st.empty()
                full_response = ""
                try:
                    stream = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=api_messages,
            stream=True,
        )
        for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                full_response += delta
                placeholder.markdown(full_response + "▌")
        placeholder.markdown(full_response)
    except Exception as e:
        full_response = f"Error: {e}"
        placeholder.error(full_response)

    st.session_state.chat_history.append(
        {"role": "assistant", "content": full_response}
    )

        
      
      
   
       
      
    

 

     

        
               
   
   
       


   

    
   
  



 
 

                      
    
  
      
     


   





 
   



      

       

            




