import os
import re
import io
import requests
import streamlit as st
from bs4 import BeautifulSoup
import pypdf
import docx
from groq import Groq
from youtube_transcript_api import YouTubeTranscriptApi

# -----------------------------------------------------------------------------
# 1. PAGE CONFIGURATION & CUSTOM NOTEBOOKLM-INSPIRED UI STYLING
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="Note AI — Intelligent Research Workspace",
    page_icon="📓",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    /* Global Typography & Clean Background */
    .main {
        background-color: #f8fafc;
    }
    /* Custom Header Banner */
    .note-header {
        background: linear-gradient(135deg, #1e293b 0%, #334155 100%);
        padding: 1.5rem 2rem;
        border-radius: 14px;
        color: #ffffff;
        margin-bottom: 1.5rem;
        box-shadow: 0 4px 12px rgba(15, 23, 42, 0.08);
    }
    .note-header h1 {
        margin: 0;
        font-size: 1.9rem;
        font-weight: 700;
        letter-spacing: -0.5px;
    }
    .note-header p {
        margin: 0.35rem 0 0 0;
        color: #cbd5e1;
        font-size: 0.98rem;
    }
    /* Source Cards */
    .source-card {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1rem 1.25rem;
        margin-bottom: 0.85rem;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.03);
    }
    .badge {
        display: inline-block;
        padding: 0.2rem 0.6rem;
        font-size: 0.75rem;
        font-weight: 600;
        border-radius: 999px;
        background-color: #e0e7ff;
        color: #3730a3;
        margin-right: 0.5rem;
    }
    /* Studio Output Containers */
    .studio-box {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1.5rem;
        margin-top: 1rem;
        box-shadow: 0 2px 6px rgba(0, 0, 0, 0.03);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# 2. GROQ CLIENT INITIALIZATION (USING STREAMLIT SECRETS)
# -----------------------------------------------------------------------------
MODEL_ID = "openai/gpt-oss-20b"


def get_groq_client():
    api_key = None
    try:
        api_key = st.secrets["GROQ_API_KEY"]
    except Exception:
        api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        return None
    return Groq(api_key=api_key)


client = get_groq_client()

# -----------------------------------------------------------------------------
# 3. SESSION STATE INITIALIZATION
# -----------------------------------------------------------------------------
if "sources" not in st.session_state:
    # Each item: {"id": str, "title": str, "type": str, "content": str}
    st.session_state.sources = []

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

if "guide_output" not in st.session_state:
    st.session_state.guide_output = ""

if "studio_output" not in st.session_state:
    st.session_state.studio_output = ""

if "storyboard_output" not in st.session_state:
    st.session_state.storyboard_output = ""


# -----------------------------------------------------------------------------
# 4. MULTI-SOURCE EXTRACTION HELPERS
# -----------------------------------------------------------------------------
def add_source(title: str, source_type: str, content: str):
    cleaned = content.strip()
    if not cleaned:
        st.warning(f"No readable text could be extracted from '{title}'.")
        return
    # Prevent exact duplicate titles
    existing_titles = {s["title"] for s in st.session_state.sources}
    final_title = title
    counter = 2
    while final_title in existing_titles:
        final_title = f"{title} ({counter})"
        counter += 1

    st.session_state.sources.append(
        {
            "id": f"src_{len(st.session_state.sources) + 1}_{os.urandom(2).hex()}",
            "title": final_title,
            "type": source_type,
            "content": cleaned,
        }
    )
    st.toast(f"Added source: {final_title}", icon="✅")


def parse_pdf(file_bytes: bytes) -> str:
    reader = pypdf.PdfReader(io.BytesIO(file_bytes))
    pages = []
    for i, page in enumerate(reader.pages):
        txt = page.extract_text()
        if txt:
            pages.append(f"[Page {i + 1}]\n{txt}")
    return "\n\n".join(pages)


def parse_docx(file_bytes: bytes) -> str:
    document = docx.Document(io.BytesIO(file_bytes))
    return "\n".join([p.text for p in document.paragraphs if p.text.strip()])


def parse_web_url(url: str) -> tuple[str, str]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        )
    }
    resp = requests.get(url, headers=headers, timeout=12)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
        tag.decompose()

    title = soup.title.string.strip() if soup.title and soup.title.string else url
    lines = [line.strip() for line in soup.get_text(separator="\n").splitlines()]
    clean_text = "\n".join([line for line in lines if line])
    return title, clean_text


def extract_youtube_id(url: str) -> str | None:
    patterns = [
        r"(?:v=|\/)([0-9A-Za-z_-]{11}).*",
        r"youtu\.be\/([0-9A-Za-z_-]{11})",
        r"shorts\/([0-9A-Za-z_-]{11})",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


def parse_youtube_transcript(url: str) -> tuple[str, str]:
    video_id = extract_youtube_id(url)
    if not video_id:
        raise ValueError("Invalid YouTube URL. Could not extract a valid 11-character Video ID.")

    # Support both newer (v1.x) and older (v0.6.x) youtube-transcript-api versions
    try:
        ytt_api = YouTubeTranscriptApi()
        transcript_data = ytt_api.fetch(video_id)
        text_segments = [snippet.text for snippet in transcript_data]
    except TypeError:
        transcript_data = YouTubeTranscriptApi.get_transcript(video_id)
        text_segments = [entry["text"] for entry in transcript_data]

    full_transcript = " ".join(text_segments)
    return f"YouTube Video ({video_id})", full_transcript


def build_combined_context(max_chars: int = 85000) -> str:
    """Combines all active sources with clear boundary tags for grounded LLM reasoning."""
    if not st.session_state.sources:
        return ""
    blocks = []
    total_len = 0
    for src in st.session_state.sources:
        header = f"=== SOURCE: {src['title']} [Type: {src['type']}] ===\n"
        body = src["content"]
        chunk = header + body + "\n\n"
        if total_len + len(chunk) > max_chars:
            remaining = max_chars - total_len
            if remaining > 200:
                blocks.append(chunk[:remaining] + "\n...[TRUNCATED DUE TO CONTEXT LIMIT]...")
            break
        blocks.append(chunk)
        total_len += len(chunk)
    return "".join(blocks)


def call_groq(system_prompt: str, user_prompt: str, temperature: float = 0.3) -> str:
    if not client:
        return (
            "⚠️ **Groq API Key Missing:** Please configure `GROQ_API_KEY` inside "
            "`.streamlit/secrets.toml` (local) or **App Settings → Secrets** (Streamlit Community Cloud)."
        )
    try:
        completion = client.chat.completions.create(
            model=MODEL_ID,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
            max_tokens=4096,
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"❌ **Groq API Error:** {str(e)}"


# -----------------------------------------------------------------------------
# 5. SIDEBAR: MULTI-SOURCE INGESTION HUB
# -----------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 📥 Add Sources")
    st.caption(f"Engine: `{MODEL_ID}`")

    if not client:
        st.error("Missing `GROQ_API_KEY` in Streamlit Secrets.")

    ingest_mode = st.radio(
        "Choose input method:",
        ["📄 Upload Files", "🌐 Website URL", "🎬 YouTube Video", "📝 Paste Text"],
        label_visibility="collapsed",
    )

    if ingest_mode == "📄 Upload Files":
        uploaded_files = st.file_uploader(
            "Upload PDF, DOCX, or TXT",
            type=["pdf", "docx", "txt"],
            accept_multiple_files=True,
        )
        if st.button("Ingest Uploaded Files", type="primary", use_container_width=True):
            if not uploaded_files:
                st.warning("Select at least one file first.")
            else:
                for up_file in uploaded_files:
                    try:
                        raw_bytes = up_file.read()
                        ext = up_file.name.split(".")[-1].lower()
                        if ext == "pdf":
                            text = parse_pdf(raw_bytes)
                            add_source(up_file.name, "PDF", text)
                        elif ext == "docx":
                            text = parse_docx(raw_bytes)
                            add_source(up_file.name, "DOCX", text)
                        elif ext == "txt":
                            text = raw_bytes.decode("utf-8", errors="ignore")
                            add_source(up_file.name, "TXT", text)
                    except Exception as err:
                        st.error(f"Failed to read {up_file.name}: {err}")

    elif ingest_mode == "🌐 Website URL":
                                          pass
