# Note AI Studio

Note AI Studio is a Streamlit app that collects text, documents, audio, video, webpages, and YouTube videos in one workspace. Ask questions about selected sources and create study materials with Groq.

## Features

- Add multiple sources: pasted text, PDF, TXT, DOCX, MP3, WAV, M4A, MP4, web pages, and YouTube links.
- Turn sources on or off, or remove them from the current session.
- Transcribe audio and video with Groq Whisper. For YouTube, the app tries captions first, then tries downloading and transcribing audio.
- Ask questions using selected sources only. Chat answers include source labels such as `[S1]`.
- Create a Summary, Study Guide, FAQ, Quiz, Timeline, and a two-host Audio Overview script.
- Play the Audio Overview using gTTS and download the script or MP3.
- Download each written studio output as a text file.
- Split long sources into pieces, summarize each piece, then combine the notes before making the final output.
- Cache successful Groq completions and transcriptions during the Streamlit session.

## Before you start

Create a Groq API key in your Groq account. The app reads it from Streamlit secrets as `GROQ_API_KEY`; it is never written into the Python file. Groq usage may have account limits or costs. This app currently requests `openai/gpt-oss-120b` for chat and `whisper-large-v3-turbo` for transcription. If Groq changes model availability, update those model IDs near the top of `app.py` to an available model in your account.

Audio transcription and AI features need a working internet connection and a valid API key. gTTS also needs internet access. Web extraction and YouTube captions/downloads depend on those sites being reachable and may fail if a site blocks automated requests.

## Run on your computer

1. Install Python 3.10 or newer.
2. Put `app.py`, `requirements.txt`, and `README.md` in the same folder.
3. Open PowerShell or Terminal in that folder.
4. (Optional but recommended) create and activate a virtual environment:

   **Windows PowerShell**

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   **macOS or Linux**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

5. Install the packages:

   ```bash
   python -m pip install -r requirements.txt
   ```

6. Create `.streamlit/secrets.toml` in the project folder. Put your real key inside:

   ```toml
   GROQ_API_KEY = "paste-your-real-key-here"
   ```

   Keep this secrets file private. Do not upload it to GitHub.

7. Start the app:

   ```bash
   python -m streamlit run app.py
   ```

8. Open the local link shown in the terminal, usually `http://localhost:8501`.

## ffmpeg for audio and video

Video-to-audio extraction and YouTube audio fallback need ffmpeg. The `imageio-ffmpeg` Python package in `requirements.txt` supplies a bundled ffmpeg executable on supported systems, which the app tries to use automatically. If that does not work on your computer or Streamlit Cloud, install ffmpeg on that system and make sure the `ffmpeg` command is available on PATH, then restart the app. Transcribing an uploaded audio file does not require local ffmpeg unless the file is too large and must be split.

## Deploy on Streamlit Community Cloud

1. Create a GitHub repository and upload the three project files. Do not upload `.streamlit/secrets.toml` or your API key.
2. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/) with GitHub.
3. Choose **Create app**, select your repository and branch, and choose `app.py` as the main file.
4. Open **Advanced settings** or the deployed app's **Settings → Secrets** area.
5. Add your key in TOML format, then save:

   ```toml
   GROQ_API_KEY = "paste-your-real-key-here"
   ```

6. Wait for the app to restart. If PDF/DOCX or another optional feature fails to import, check the app logs and confirm that `requirements.txt` was selected from the project root.
7. For MP4 extraction or YouTube audio fallback, check that bundled ffmpeg works in the Cloud container. If it does not, Cloud may require a system ffmpeg install. A `packages.txt` file is the usual way to request system packages on Streamlit Cloud; it is intentionally not included here because this project is limited to the three requested files. Most other source types can still be used without video extraction.

## Data and source limits

Sources, chat, and outputs live in Streamlit session memory, not a database. They can disappear when the session ends, the app restarts, or the hosting service sleeps. The app sends selected source text or audio to Groq when you request an AI answer or transcription. Avoid adding private or sensitive documents unless you are comfortable with that processing. Chat is instructed to answer from selected source text and cite sources, but AI can still make mistakes; verify important answers against the original material.

Uploaded files are limited in the interface to 200 MB. Groq has its own audio upload limits, so large audio is split into smaller pieces using ffmpeg before transcription. Very long sources may require many Groq requests and may take time or reach account rate limits. gTTS creates a spoken version of the first part of a long audio-overview script so it remains a manageable download.

## Test checklist

- [ ] Install packages and start the app with the commands above.
- [ ] Add pasted text, turn it off and on, then remove it.
- [ ] Add a small TXT, text-based PDF, and DOCX file.
- [ ] Add a short MP3, WAV, or M4A file and confirm a transcript appears as a source.
- [ ] Add a short MP4 and check that audio extraction and transcription work (ffmpeg required).
- [ ] Add a public article URL and check that the extracted text can be queried.
- [ ] Add a YouTube link with captions; then, if practical, test a video without captions to check audio fallback.
- [ ] Ask a question answered by a source and check for a citation like `[S1]`.
- [ ] Ask a question not answered by the selected sources and check that the app says the sources do not say.
- [ ] Create each studio output, play the Audio Overview, and download the text and MP3.
- [ ] Test without `GROQ_API_KEY` and confirm the app displays a friendly setup message instead of crashing.
