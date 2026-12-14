"""Note AI Studio: study tools for your documents, media, and web sources."""

from __future__ import annotations

import hashlib
import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import streamlit as st

st.set_page_config(page_title="Note AI Studio", page_icon="📚", layout="wide")
st.markdown("""
<style>
.stApp{background:linear-gradient(135deg,#fbf8ff,#f6f3ff 55%,#fff6fb)}
[data-testid="stSidebar"]{background:#f0eaff}
.block-container{max-width:1200px;padding-top:1.4rem}
div.stButton>button{border-radius:12px;min-height:2.7rem;font-weight:650}
.hero{padding:1.2rem 1.5rem;border-radius:20px;color:white;background:linear-gradient(115deg,#58378f,#9061c2 68%,#d479a6);margin-bottom:1rem}
.hero h1,.hero p{color:white}
</style>
""", unsafe_allow_html=True)
st.markdown('<div class="hero"><h1>📚 Note AI Studio</h1><p>Bring sources together, ask questions, and make study materials.</p></div>', unsafe_allow_html=True)
st.caption("Sources, chats, and outputs are held in this Streamlit session. They are not saved in a database.")

CHAT_MODEL = "openai/gpt-oss-120b"
WHISPER_MODEL = "whisper-large-v3-turbo"
CHUNK_WORDS = 1100
MAX_UPLOAD_MB = 200

for name, initial in (("sources", []), ("outputs", {}), ("chat", [])):
    if name not in st.session_state:
        st.session_state[name] = initial


def api_key() -> str | None:
    try:
        key = st.secrets.get("GROQ_API_KEY", "")
        return key.strip() or None
    except Exception:
        return None


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def chunks(text: str, size: int = CHUNK_WORDS) -> list[str]:
    words = text.split()
    return [" ".join(words[i:i + size]) for i in range(0, len(words), size)]


@st.cache_data(show_spinner=False, max_entries=48)
def groq_text(system: str, prompt: str, key: str) -> str:
    try:
        from groq import Groq
        result = Groq(api_key=key).chat.completions.create(
            model=CHAT_MODEL,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=1800,
        )
        return result.choices[0].message.content or "The model returned an empty response."
    except Exception as exc:
        raise RuntimeError(f"Groq could not answer this request: {exc}") from exc


@st.cache_data(show_spinner=False, max_entries=32)
def groq_transcribe(data: bytes, filename: str, key: str) -> str:
    try:
        from groq import Groq
        result = Groq(api_key=key).audio.transcriptions.create(
            file=(filename, data), model=WHISPER_MODEL, response_format="text"
        )
        return result if isinstance(result, str) else getattr(result, "text", str(result))
    except Exception as exc:
        raise RuntimeError(f"Groq transcription failed: {exc}") from exc


def transcribe(data: bytes, filename: str) -> str:
    key = api_key()
    if not key:
        raise RuntimeError("Add GROQ_API_KEY in Streamlit secrets to transcribe audio.")
    if len(data) <= 23 * 1024 * 1024:
        return groq_transcribe(data, filename, key)
    ffmpeg = ffmpeg_path()
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / ("input" + (Path(filename).suffix or ".mp3"))
        source.write_bytes(data)
        pattern = str(Path(folder) / "part_%03d.mp3")
        run = subprocess.run([ffmpeg, "-y", "-i", str(source), "-f", "segment", "-segment_time", "600", "-ac", "1", "-ar", "16000", "-b:a", "48k", pattern], capture_output=True, text=True, timeout=1200)
        if run.returncode:
            raise RuntimeError("Could not split this large audio file. Check ffmpeg installation.")
        files = sorted(Path(folder).glob("part_*.mp3"))
        if not files:
            raise RuntimeError("No audio parts were created.")
        results = []
        for i, part in enumerate(files, 1):
            with st.spinner(f"Transcribing part {i} of {len(files)}..."):
                results.append(groq_transcribe(part.read_bytes(), part.name, key))
        return "\n\n".join(results)


def ffmpeg_path() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError("ffmpeg is unavailable. Install ffmpeg and restart the app.") from exc


def extract_video_audio(data: bytes) -> bytes:
    ffmpeg = ffmpeg_path()
    with tempfile.TemporaryDirectory() as folder:
        src, dst = Path(folder) / "video.mp4", Path(folder) / "audio.mp3"
        src.write_bytes(data)
        run = subprocess.run([ffmpeg, "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k", str(dst)], capture_output=True, text=True, timeout=900)
        if run.returncode or not dst.exists():
            raise RuntimeError("Could not extract audio from this video. Check that it contains an audio track.")
        return dst.read_bytes()


def add_source(name: str, kind: str, text: str) -> bool:
    text = text.strip()
    if not text:
        st.error("No readable text was found in this source.")
        return False
    key = digest(text)
    if any(s["hash"] == key for s in st.session_state.sources):
        st.info("That source is already in your list.")
        return False
    st.session_state.sources.append({"id": key[:12], "hash": key, "name": name, "kind": kind, "text": text, "enabled": True})
    st.success(f"Added {name}.")
    return True


def selected_sources() -> list[dict]:
    return [s for s in st.session_state.sources if s["enabled"]]


def make_studio(task: str, instructions: str) -> str:
    key = api_key()
    sources = selected_sources()
    if not key:
        raise RuntimeError("Add GROQ_API_KEY in Streamlit secrets to use AI features.")
    if not sources:
        raise RuntimeError("Add and turn on at least one source first.")
    summaries = []
    for n, source in enumerate(sources, 1):
        label = f"S{n}: {source['name']}"
        pieces = chunks(source["text"])
        notes = []
        for i, piece in enumerate(pieces, 1):
            with st.spinner(f"Reading {source['name']} (part {i}/{len(pieces)})..."):
                notes.append(groq_text("Summarize source text accurately. Do not add facts.", f"Make concise notes for {label}, part {i}/{len(pieces)}. Preserve key details.\n\n{piece}", key))
        if len(notes) > 1:
            with st.spinner(f"Combining notes for {source['name']}..."):
                notes = [groq_text("Combine notes accurately without adding facts.", f"Combine these notes from {label}; retain useful details:\n\n" + "\n\n".join(notes), key)]
        summaries.append(f"[{label}]\n{notes[0]}")
    source_notes = "\n\n".join(summaries)
    # Reduce combined notes in several passes for very large collections.
    while len(source_notes.split()) > CHUNK_WORDS * 2:
        reduced = []
        for piece in chunks(source_notes):
            with st.spinner("Combining source summaries..."):
                reduced.append(groq_text("Compress notes. Preserve source labels such as S1 exactly.", piece, key))
        source_notes = "\n\n".join(reduced)
    prompt = (f"Task: {task}\nInstructions: {instructions}\n\nUse only these source notes. Cite important claims with exact labels such as [S1]. If the sources do not contain the answer, say so. Do not invent facts or citations.\n\n{source_notes}")
    with st.spinner("Creating your output..."):
        return groq_text("You are a careful study assistant. Use only supplied notes and cite sources.", prompt, key)


def youtube_id(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.hostname in {"youtu.be", "www.youtu.be"}:
        return parsed.path.strip("/").split("/")[0]
    if parsed.hostname and parsed.hostname.endswith("youtube.com"):
        if parsed.path == "/watch":
            return parse_qs(parsed.query).get("v", [None])[0]
        if parsed.path.startswith(("/shorts/", "/embed/", "/live/")):
            return parsed.path.split("/")[2]
    return None


def youtube_captions(video_id: str) -> str:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        fetched = YouTubeTranscriptApi().fetch(video_id)
        lines = []
        for item in fetched:
            value = getattr(item, "text", None)
            if value is None and isinstance(item, dict):
                value = item.get("text", "")
            if value:
                lines.append(str(value))
        return "\n".join(lines)
    except Exception:
        return ""


def youtube_audio(url: str) -> tuple[bytes, str]:
    ffmpeg = ffmpeg_path()
    try:
        import yt_dlp
        with tempfile.TemporaryDirectory() as folder:
            template = str(Path(folder) / "video.%(ext)s")
            options = {"format": "bestaudio/best", "outtmpl": template, "noplaylist": True, "quiet": True, "no_warnings": True, "ffmpeg_location": ffmpeg, "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "64"}]}
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=True)
            files = list(Path(folder).glob("video.*"))
            audio = next((p for p in files if p.suffix.lower() == ".mp3"), files[0] if files else None)
            if audio is None:
                raise RuntimeError("No audio file was created.")
            return audio.read_bytes(), info.get("title", "YouTube audio")
    except Exception as exc:
        raise RuntimeError(f"Could not download YouTube audio: {exc}") from exc


def process_upload(upload) -> tuple[str, str]:
    suffix = Path(upload.name).suffix.lower()
    if suffix == ".txt":
        return upload.getvalue().decode("utf-8-sig", errors="replace"), "TXT"
    if suffix == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(upload.getvalue()))
        return "\n\n".join(page.extract_text() or "" for page in reader.pages), "PDF"
    if suffix == ".docx":
        from docx import Document
        doc = Document(io.BytesIO(upload.getvalue()))
        lines = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            lines.extend(" | ".join(c.text for c in row.cells) for row in table.rows)
        return "\n".join(lines), "DOCX"
    if suffix in {".mp3", ".wav", ".m4a"}:
        return transcribe(upload.getvalue(), upload.name), "Audio transcript"
    if suffix == ".mp4":
        return transcribe(extract_video_audio(upload.getvalue()), Path(upload.name).stem + ".mp3"), "Video transcript"
    raise RuntimeError("Unsupported file type.")


with st.sidebar:
    st.header("Sources")
    st.caption("Toggle a source off to leave it out of chat and studio outputs.")
    for source in list(st.session_state.sources):
        cols = st.columns([0.72, 0.28])
        source["enabled"] = cols[0].checkbox(source["name"], value=source["enabled"], key="on_" + source["id"])
        if cols[1].button("Remove", key="rm_" + source["id"]):
            st.session_state.sources = [s for s in st.session_state.sources if s["id"] != source["id"]]
            st.rerun()
    if st.session_state.sources:
        st.caption(f"{len(selected_sources())} of {len(st.session_state.sources)} selected")
    with st.expander("Add a source", expanded=not st.session_state.sources):
        kind = st.radio("Type", ["Text", "File", "Web URL", "YouTube URL"], horizontal=True, label_visibility="collapsed")
        if kind == "Text":
            name = st.text_input("Source name", "My notes")
            body = st.text_area("Paste text", height=130)
            if st.button("Add text source", use_container_width=True):
                if add_source(name or "Pasted text", "Text", body): st.rerun()
        elif kind == "File":
            files = st.file_uploader("Choose files", type=["pdf", "txt", "docx", "mp3", "wav", "m4a", "mp4"], accept_multiple_files=True, help=f"Maximum {MAX_UPLOAD_MB} MB per file.")
            if st.button("Process files", disabled=not files, use_container_width=True):
                for upload in files or []:
                    if upload.size > MAX_UPLOAD_MB * 1024 * 1024:
                        st.error(f"{upload.name} exceeds {MAX_UPLOAD_MB} MB.")
                        continue
                    try:
                        with st.spinner(f"Processing {upload.name}..."):
                            text, file_kind = process_upload(upload)
                        add_source(upload.name, file_kind, text)
                    except Exception as exc:
                        st.error(f"Could not process {upload.name}: {exc}")
                st.rerun()
        elif kind == "Web URL":
            url = st.text_input("Page URL", placeholder="https://example.com/article")
            if st.button("Add webpage", use_container_width=True):
                if not re.match(r"^https?://", url.strip(), re.I):
                    st.error("Enter a full link starting with http:// or https://.")
                else:
                    try:
                        import trafilatura
                        with st.spinner("Extracting main page text..."):
                            downloaded = trafilatura.fetch_url(url.strip())
                            text = trafilatura.extract(downloaded, include_comments=False, include_tables=True) if downloaded else None
                        if not text: raise RuntimeError("No readable main text found. The page may block automated reading.")
                        if add_source(url.strip(), "Webpage", text): st.rerun()
                    except Exception as exc:
                        st.error(f"Could not read the webpage: {exc}")
        else:
            url = st.text_input("YouTube URL", placeholder="https://youtube.com/watch?v=...")
            if st.button("Add YouTube video", use_container_width=True):
                vid = youtube_id(url.strip())
                if not vid:
                    st.error("Enter a valid YouTube video URL.")
                else:
                    try:
                        with st.spinner("Checking for captions..."):
                            text = youtube_captions(vid)
                        title = url.strip()
                        if not text:
                            with st.spinner("No captions found. Downloading audio and transcribing..."):
                                audio, title = youtube_audio(url.strip())
                                text = transcribe(audio, "youtube.mp3")
                        if add_source(title, "YouTube transcript", text): st.rerun()
                    except Exception as exc:
                        st.error(f"Could not process this YouTube video: {exc}")

left, right = st.columns([1.15, 0.85], gap="large")
with left:
    st.subheader("Chat with your sources")
    for message in st.session_state.chat:
        with st.chat_message(message["role"]): st.markdown(message["text"])
    question = st.chat_input("Ask about selected sources")
    if question:
        st.session_state.chat.append({"role": "user", "text": question})
        with st.chat_message("user"): st.markdown(question)
        sources = selected_sources()
        if not sources:
            answer = "Turn on at least one source in the sidebar first."
        elif not api_key():
            answer = "Add GROQ_API_KEY in Streamlit secrets to use chat."
        else:
            terms = {w.lower() for w in re.findall(r"\w+", question) if len(w) > 2}
            ranked = []
            for n, source in enumerate(sources, 1):
                label = f"S{n}: {source['name']}"
                for part in chunks(source["text"], 850):
                    overlap = len(terms & {w.lower() for w in re.findall(r"\w+", part) if len(w) > 2})
                    ranked.append((overlap, label, part))
            ranked.sort(key=lambda row: row[0], reverse=True)
            context = "\n\n".join(f"[{label}]\n{part}" for _, label, part in ranked[:6])
            try:
                with st.spinner("Searching selected sources..."):
                    answer = groq_text("Answer only from the supplied source text. Cite claims with exact labels such as [S1]. If the answer is absent, say so. Do not use outside knowledge.", f"SOURCE TEXT:\n{context}\n\nQUESTION:\n{question}", api_key())
            except Exception as exc:
                answer = f"Sorry, chat could not finish: {exc}"
        st.session_state.chat.append({"role": "assistant", "text": answer})
        with st.chat_message("assistant"): st.markdown(answer)

actions = {
    "Summary": "Write a clear summary with main ideas and important details.",
    "Study Guide": "Create a study guide with headings, key concepts, and review points.",
    "FAQ": "Write useful questions and answers grounded in the sources.",
    "Quiz": "Create 8 quiz questions with answers and brief explanations.",
    "Timeline": "List events in chronological order; include dates only if provided.",
    "Audio Overview": "Write a conversational podcast script between Host 1 and Host 2. Keep it factual.",
}
with right:
    st.subheader("Studio")
    for title, instruction in actions.items():
        key = title.lower().replace(" ", "_")
        if st.button(title, key="make_" + key, use_container_width=True):
            try:
                st.session_state.outputs[key] = make_studio(title, instruction)
                st.rerun()
            except Exception as exc:
                st.error(f"Could not create {title}: {exc}")
    if st.button("🎧 Create and play audio overview", use_container_width=True):
        try:
            script = st.session_state.outputs.get("audio_overview") or make_studio("Audio Overview", actions["Audio Overview"])
            st.session_state.outputs["audio_overview"] = script
            from gtts import gTTS
            with st.spinner("Creating spoken audio..."):
                buffer = io.BytesIO()
                gTTS(text=script[:4500], lang="en").write_to_fp(buffer)
            st.session_state.outputs["audio_mp3"] = buffer.getvalue()
            st.rerun()
        except Exception as exc:
            st.error(f"Could not create audio. Check your internet connection and try again. ({exc})")
    if st.session_state.outputs.get("audio_mp3"):
        st.audio(st.session_state.outputs["audio_mp3"], format="audio/mp3")
        st.download_button("Download Audio Overview (.mp3)", st.session_state.outputs["audio_mp3"], "note-ai-audio-overview.mp3", "audio/mpeg")

for title in actions:
    key = title.lower().replace(" ", "_")
    if st.session_state.outputs.get(key):
        st.markdown(f"### {title}")
        st.markdown(st.session_state.outputs[key])
        st.download_button(f"Download {title} (.txt)", st.session_state.outputs[key].encode(), f"note-ai-{key}.txt", "text/plain", key="download_" + key)

with st.expander("Selected sources and citation labels"):
    if selected_sources():
        for n, source in enumerate(selected_sources(), 1):
            st.write(f"[S{n}] {source['name']} · {source['kind']} · {len(source['text'].split())} words")
    else:
        st.write("No selected sources.")
