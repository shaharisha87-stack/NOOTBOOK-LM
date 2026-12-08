# 📓 Note AI — Grounded Research & Studio Assistant

**Note AI** is an open-source, NotebookLM-inspired research workspace built with **Streamlit** and powered by **Groq (`openai/gpt-oss-20b`)**. Upload documents, scrape web articles, pull YouTube transcripts, and generate grounded answers, audio overviews, study guides, briefings, and video storyboards—all strictly anchored to your uploaded sources.

---

## ✨ Key Features

- **Multi-Source Ingestion:**
  - **Documents:** Upload `.pdf`, `.docx`, and `.txt` files.
  - **Web Articles:** Extract clean readable text from public URLs.
  - **YouTube Videos:** Automatically fetch and index video transcripts.
  - **Pasted Notes:** Add raw text snippets directly to your notebook.
- **Selective Source Grounding:** Toggle individual sources on or off in the sidebar to control what context the AI uses at any moment.
- **4 Interactive Workspace Tabs:**
  1. **💬 Chat & Guide:** Source-grounded Q&A with inline citations (`[Source Title]`), automatic Executive Notebook Guide generation, and one-click starter questions.
  2. **🎙️ Studio:** Generate deep-dive **Podcast Audio Overview Scripts** (Host A & Host B dialogue), **Study Guides** (key terms, concepts, quiz questions), **Briefing Docs**, and **FAQs**—each with one-click Markdown download.
  3. **📚 Sources:** Manage your knowledge base, toggle active status, inspect extracted word/character counts, preview raw extracted content, or delete sources.
  4. **🎬 Video Overview Script & Storyboard:** Turn your sources into a structured explainer video production plan complete with scene-by-scene narration, visual direction, on-screen text overlays, and B-roll cues.

---

## 🚀 Local Setup

1. **Clone the repository:**
   ```bash
   git clone [https://github.com/your-username/note-ai.git](https://github.com/your-username/note-ai.git)
   cd note-ai
