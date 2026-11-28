# Intellia · GapFinder AI

**Find what a student doesn't know — and plan exactly what to study next.**

GapFinder is a study-gap diagnosis tool. Instead of only answering questions, it reads the student's *own* course material (syllabus, notes, textbook chapters, past papers), quizzes them on it, works out which topics are weak, and builds a day-by-day revision plan that re-ranks itself after every quiz.

Every question, explanation and citation comes from the uploaded material. If the material doesn't cover something, the app says so instead of guessing.

```
Upload ──► Topic map ──► Diagnostic quiz ──► Gap report ──► Revision plan ──► Re-test ──► Plan updates
```

![Landing page](gapfinder/docs/screenshots/01-landing.png)

---

## Contents

1. [Features](#features)
2. [Screenshots](#screenshots)
3. [Quick start](#quick-start)
4. [Deploy to Vercel](#deploy-to-vercel)
5. [Configuration and AI providers](#configuration-and-ai-providers)
5. [Architecture](#architecture)
6. [Workflow: from upload to revision plan](#workflow-from-upload-to-revision-plan)
7. [How each stage works](#how-each-stage-works)
8. [Diagnosis maths](#diagnosis-maths)
9. [Grounding safeguards](#grounding-safeguards)
10. [AI status and offline mode](#ai-status-and-offline-mode)
11. [REST API reference](#rest-api-reference)
12. [Data model](#data-model)
13. [Project structure](#project-structure)
14. [Writing your own material](#writing-your-own-material)
15. [Demo account and sample data](#demo-account-and-sample-data)
16. [Troubleshooting](#troubleshooting)
17. [Limitations and future scope](#limitations-and-future-scope)

---

## Features

| # | Feature | What it does | Where in the code |
|---|---|---|---|
| 1 | **Material upload** | Upload PDF / `.txt` / `.md` files or paste text, tagged as *syllabus*, *textbook*, *notes* or *past paper*. PDFs keep page numbers for citations. | Materials tab · `rag.read_upload`, `engine.ingest` |
| 2 | **Topic map** | Turns the syllabus into units and topics, links each topic to the textbook sections that cover it, and maps every past-paper question to a topic (exam frequency). No syllabus? It can build topics from the notes' own headings. | Topic map tab · `engine.build_topic_map`, `engine.topics_from_notes`, `engine.map_past_questions` |
| 3 | **Diagnostic quiz** | Questions are generated from retrieved passages of the student's textbook, each showing the section it came from. The first quiz covers every topic; later quizzes focus on weak ones. | Quiz tab · `engine.create_quiz`, `engine.allocate` |
| 4 | **Grading with explanations** | Multiple-choice is marked exactly; short answers are graded by the model (or by keyword overlap offline). Every answer is explained from the source passage. | `engine.submit_quiz`, `engine.evaluate_one` |
| 5 | **Gap report** | Every topic is classified **weak / medium / strong / not tested**, with a plain-English reason (score, missed concepts, improvement, exam frequency) and a priority score. | Gap report tab · `engine.gap_report` |
| 6 | **Revision plan** | Splits the student's available days × hours by priority, interleaves topics across days, lists what to read, which concepts to fix and which past-paper questions to practise, and ends with a re-test. Rebuilt after every quiz, showing what changed. | Plan tab · `engine.make_plan`, `engine.plan_changes` |
| 7 | **Explain a topic** | Answers questions **only** from the uploaded material with numbered citations, shown side by side with the retrieved evidence. Refuses questions the material doesn't cover. | Explain tab · `engine.explain` |
| 8 | **Progress dashboard** | Overall and per-topic scores per attempt, plus the biggest changes. | Progress tab · `engine.progress` |
| 9 | **Step-by-step flow** | The app always opens on Materials; each step unlocks only when the one before it is done. | `public/static/app.js` (`unlocked`, `go`) |
| 10 | **Accounts** | Register / log in; every user's data is stored separately in SQLite. One-click demo account. | `app.py` |
| 11 | **Works without AI** | With no API key, or when credits run out, the full loop still works using deterministic offline generators, and the sidebar says why the AI is off. | `llm.py`, `engine.offline_questions` |

---

## Screenshots

| Materials (step 1) | Topic map (step 2) |
|---|---|
| ![Materials](gapfinder/docs/screenshots/02-materials.png) | ![Topic map](gapfinder/docs/screenshots/03-topic-map.png) |

| Diagnostic quiz (step 3) | Gap report (step 4) |
|---|---|
| ![Quiz](gapfinder/docs/screenshots/04-quiz.png) | ![Gap report](gapfinder/docs/screenshots/05-gap-report.png) |

| Revision plan (step 5) | Explain a topic |
|---|---|
| ![Plan](gapfinder/docs/screenshots/06-revision-plan.png) | ![Explain](gapfinder/docs/screenshots/07-explain.png) |

| Progress |
|---|
| ![Progress](gapfinder/docs/screenshots/08-progress.png) |

---

## Quick start

**Requirements:** Python 3.10+ (developed on 3.12). No database server, no build step, no Node.js.

```bash
git clone https://github.com/nithishjude/intellia.git
cd intellia/gapfinder

python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5000**.

| URL | What it is |
|---|---|
| `/` | Landing page |
| `/app` | The app (log in or register) |
| `/demo` | Opens the app already logged in to the demo account |

**Demo login:** `demo@gapfinder.ai` / `demo123`

On first start the app creates `gapfinder.db` (SQLite) and the demo account with the sample Data Structures material. The app runs fully in **offline mode** until you add an AI key (next section).

Dependencies (`requirements.txt`): `flask` (web server), `pypdf` (PDF text extraction), `anthropic` (only used if a Claude key is set). Retrieval (BM25) and all diagnosis logic are pure Python with no extra libraries.

---

## Deploy to Vercel

The app deploys to Vercel as a Python (Flask) function, with the front end served from Vercel's CDN.

**One-time setup (GitHub import):**

1. Go to [vercel.com/new](https://vercel.com/new) and import `nithishjude/intellia`.
2. **Root Directory:** click *Edit* and choose **`gapfinder`** (the repo root only holds the README). Framework preset: **Flask** (detected automatically).
3. **Environment Variables:**

   | Name | Value |
   |---|---|
   | `GROQ_API_KEY` | your Groq key (`gsk_…`) |
   | `GAPFINDER_SECRET` | a long random string, e.g. the output of `python -c "import secrets; print(secrets.token_hex(32))"` |

4. Click **Deploy**. Every later `git push` to `main` redeploys automatically.

**How the online version differs from running locally:**

| | Local (`python app.py`) | Vercel |
|---|---|---|
| Database | `gapfinder/gapfinder.db`, permanent | SQLite in `/tmp`, **temporary**: each new instance starts fresh with only the demo account |
| Accounts / uploads / quiz history | Kept | May reset at any time; the app shows a notice |
| Upload size | 25 MB | 4 MB per upload (Vercel's request limit is 4.5 MB) |
| Static files | Served by Flask | Served by Vercel's CDN from `public/static` |

Each Vercel instance has its own temporary database, so logins are identified by **email** (never by id) in a cookie signed with `GAPFINDER_SECRET`. **Set the same `GAPFINDER_SECRET` on Vercel**: if instances signed cookies with different keys, every request after logging in would return 401. (If it's unset, a stable key is derived from your API keys as a fallback.)

- The **demo account** exists on every instance, so it stays logged in wherever a request lands.
- An **account you register online** exists only on the instance that created it. If a request lands elsewhere, the user is asked to log in again, and a session can never open another person's data.

For permanent accounts and data, move `db.py` to a hosted database such as Neon Postgres or Turso.

---

## Configuration and AI providers

Settings live in `gapfinder/.env` (it is git-ignored, so keys are never committed). Create it like this:

```ini
# Groq: free tier, no card needed. Create a key at https://console.groq.com/keys
GROQ_API_KEY=gsk_your_key_here

# Hugging Face: needs purchased credits or PRO
# HF_TOKEN=hf_your_token_here

# Claude (Anthropic API)
# ANTHROPIC_API_KEY=sk-ant-...

# Optional: choose a specific model from the provider in use
# GAPFINDER_MODEL=openai/gpt-oss-120b
```

Restart `python app.py` after editing.

### How the provider is chosen

The first provider with a key wins:

```mermaid
flowchart LR
    A[Start] --> B{GAPFINDER_OFFLINE=1?}
    B -- yes --> OFF[Offline mode]
    B -- no --> C{GAPFINDER_PROVIDER set?}
    C -- yes --> F[Use that provider]
    C -- no --> D{ANTHROPIC_API_KEY?}
    D -- yes --> CL[Claude]
    D -- no --> E{GROQ_API_KEY?}
    E -- yes --> GQ[Groq]
    E -- no --> H{HF_TOKEN?}
    H -- yes --> HF[Hugging Face]
    H -- no --> OFF
```

| Provider | Cost | Default model → fallbacks | Notes |
|---|---|---|---|
| **Claude** | Paid API | `claude-opus-5-5` | Uses the Anthropic SDK. |
| **Groq** | **Free tier, no card** | `openai/gpt-oss-120b` → `qwen/qwen3.8-27b` → `openai/gpt-oss-20b` | Free limits are per model, per minute and per day. When one model's limit is hit, the next is tried, and every new call starts again from the first. Check your limits at console.groq.com. |
| **Hugging Face** | Purchased credits or PRO | `meta-llama/Llama-3.1-8B-Instruct` → `Qwen/Qwen2.5-72B-Instruct` → `Qwen/Qwen2.5-7B-Instruct` | Free accounts may have no monthly inference credits; calls then fail with 402. |
| **Offline** | Free | — | Fill-in-the-blank questions cut from the textbook; extractive answers that quote the source. |

### All environment variables

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Groq key (free tier). |
| `HF_TOKEN` / `HUGGINGFACEHUB_API_TOKEN` | Hugging Face token. |
| `ANTHROPIC_API_KEY` | Claude key. |
| `GAPFINDER_PROVIDER` | Force `claude`, `groq`, `huggingface` or `offline`. |
| `GAPFINDER_OFFLINE` | `1` forces offline mode. |
| `GAPFINDER_MODEL` | Override the model name for the active provider. |
| `GROQ_BASE_URL`, `HF_BASE_URL` | Override the OpenAI-compatible endpoint. |
| `GAPFINDER_DB` | Path of the SQLite file (default `gapfinder/gapfinder.db`). |
| `GAPFINDER_SECRET` | Session signing secret. Set a long random value for any shared deployment. |
| `PORT` | Server port (default `5000`). |

Placeholder values such as `hf_xxxx…` or `gsk_xxxx…` are ignored, so a template `.env` never switches the AI on by accident.

---

## Architecture

GapFinder is a single Flask process serving a vanilla-JavaScript single-page app and a JSON API, backed by one SQLite file. The core design rule is a strict split between **retrieval**, **generation** and **diagnosis**:

```mermaid
flowchart TB
    subgraph Browser["Browser — public/static/ (vanilla JS, no build step)"]
        UI["index.html + app.js<br/>Materials · Topic map · Quiz · Gap report · Plan · Explain · Progress"]
        LP["landing.html"]
    end

    subgraph Server["Flask server — app.py"]
        API["JSON API + session auth<br/>/api/*"]
    end

    subgraph Core["Core modules"]
        RAG["rag.py — RETRIEVAL<br/>parse PDF/text · chunk · BM25 search<br/><i>no LLM</i>"]
        ENG["engine.py — DIAGNOSIS<br/>topic map · quiz allocation · marking<br/>mastery · gap report · plan · explain<br/><i>deterministic</i>"]
        LLM["llm.py — GENERATION<br/>questions · feedback · grading · explanations<br/><i>only sees retrieved passages</i>"]
    end

    DB[("SQLite<br/>gapfinder.db")]
    AI["AI provider<br/>Claude · Groq · Hugging Face"]
    OFF["Offline generators<br/>(engine.offline_questions,<br/>extractive answers)"]

    UI <-->|fetch JSON| API
    API --> ENG
    ENG --> RAG
    ENG --> LLM
    LLM -->|HTTPS| AI
    LLM -.->|no key / out of credits / error| OFF
    ENG <--> DB
    API <--> DB
```

| Layer | File | Uses an LLM? | Responsibility |
|---|---|---|---|
| Web / API | `app.py` | No | Routes, login sessions, uploads, demo seeding, `.env` loading. |
| Retrieval | `rag.py` | **No** | Read PDFs and text, clean PDF artefacts, split into ~110-word chunks that remember their chapter, section and page, rank chunks with BM25, split past papers into questions. |
| Generation | `llm.py` | **Yes** | Receives **only** retrieved passages. Writes questions, MCQ feedback, short-answer grades and topic explanations. Handles provider choice, model fallback and the offline status. |
| Diagnosis | `engine.py` | No (calls `llm.py` when available) | Topic map, question allocation, validation of generated questions, marking, mastery, weak/medium/strong classification, priority, revision plan, explain-with-refusal, progress. |
| Storage | `db.py` | No | SQLite schema and helpers. |
| Front end | `public/static/` | No | Single-page UI: router, step locking, AI status chip, all views. |

---

## Workflow: from upload to revision plan

### The student's journey

```mermaid
flowchart LR
    S1["1. Materials<br/>upload syllabus,<br/>textbook/notes,<br/>past papers"] --> S2["2. Topic map<br/>units → topics,<br/>linked sections,<br/>exam frequency"]
    S2 --> S3["3. Diagnostic quiz<br/>grounded questions<br/>with citations"]
    S3 --> S4["4. Gap report<br/>weak / medium /<br/>strong / untested"]
    S4 --> S5["5. Revision plan<br/>days × hours,<br/>priority-ordered"]
    S5 --> RT["Re-test<br/>(new quiz on<br/>weak topics)"]
    RT --> S4
    S2 -.-> EX["Explain a topic<br/>(any time)"]
    S4 -.-> PR["Progress<br/>(per attempt)"]
```

Steps unlock in order:

| Step | Unlocks when |
|---|---|
| Materials | Always open (the app always starts here) |
| Topic map | A syllabus is uploaded |
| Diagnostic quiz | A syllabus **and** notes or a textbook are uploaded |
| Gap report, Revision plan, Progress | The first quiz is submitted |
| Explain a topic | Notes or a textbook are uploaded |

### What happens on upload

```mermaid
sequenceDiagram
    actor S as Student
    participant UI as app.js
    participant API as app.py
    participant E as engine.py
    participant R as rag.py
    participant L as llm.py
    participant DB as SQLite

    S->>UI: choose type + file(s)
    UI->>API: POST /api/upload (multipart)
    API->>R: read_upload() — PDF pages / text, NFKC, strip headers
    API->>E: ingest(title, doc_type, pages)
    alt past paper
        E->>R: split_past_paper() → individual questions
        E->>DB: insert past_questions
    else syllabus / textbook / notes
        E->>R: chunk_document() → ~110-word chunks with section + page
        E->>DB: insert chunks
    end
    opt syllabus
        E->>L: parse_syllabus() (if AI available)
        E->>E: else heuristic_syllabus() — "Unit N:" + "- Topic: keywords"
        E->>DB: upsert topics (ids kept so history survives re-uploads)
    end
    E->>R: BM25 over topic evidence
    E->>DB: map each past question → best topic, update exam_freq
    API-->>UI: {added: [doc ids]}
```

### What happens in a quiz cycle

```mermaid
sequenceDiagram
    actor S as Student
    participant API as app.py
    participant E as engine.py
    participant R as rag.py
    participant L as llm.py
    participant DB as SQLite

    S->>API: POST /api/quiz
    API->>E: create_quiz()
    E->>E: allocate() — questions per topic from the gap report
    E->>R: topic_evidence() — BM25 passages per topic
    alt AI available
        E->>L: generate_questions(topic specs + passages)
        L-->>E: JSON questions (each cites a passage_id)
        E->>E: validate_generated() — drop any question citing a passage not retrieved for its topic
    end
    E->>E: offline_questions() tops up any topic still short
    E->>DB: save quiz (answers hidden from client)
    API-->>S: questions + citations

    S->>API: POST /api/quiz/{id}/submit {answers}
    API->>E: submit_quiz()
    par each question (thread pool)
        E->>E: MCQ exact match / short answer graded
        E->>L: explain_mcq() or grade_short() (if AI available)
    end
    E->>DB: topic_results (correct, total, missed concepts)
    E->>E: make_plan() — new revision plan + list of changes
    API-->>S: score, per-question explanations, updated plan
```

---

## How each stage works

### 1. Ingestion and chunking (`rag.py`)

- **PDFs** are read page by page with `pypdf`. Text is Unicode-normalised (NFKC, so ligatures like `ﬁ` become `fi`), running headers/footers that repeat on ≥30% of pages are removed, and words broken by shifted fonts are repaired.
- **Chunking** walks the text line by line. Headings (`#`, `Chapter`, `Unit`, `4.3 Stacks`, …) set a two-level section path such as `Chapter 4 › 4.3 Stacks`. Body text is collected into chunks of about **110 words**, split at paragraph breaks where possible. Each chunk stores its `section` and `page`, which become the citation shown in the UI, e.g. `cs_notes_data_structures.txt › 4.3 Stacks`.
- **Past papers** are split on question numbers (`Q1.`, `1)`, `Question 3:` …); mark allocations like `[3 marks]` are stripped.

### 2. Retrieval (BM25)

A small, dependency-free BM25 index (`k1 = 1.4`, `b = 0.75`) over chunks. Tokens are lower-cased, stop-words removed and lightly stemmed. Section headings are indexed **twice** so a query like "Photosynthesis" lands on the section with that name.

`topic_evidence()` searches with `topic name ×2 + keywords`, drops weak tail matches (below 55% of the top score), and if a section heading names the topic, that section wins outright — so a topic's questions never come from another topic's section.

### 3. Topic map (`engine.py`)

- With AI: `llm.parse_syllabus()` extracts units, topics and keywords.
- Without AI (or if parsing fails): `heuristic_syllabus()` reads `Unit N:` headings and `- Topic: keyword, keyword` lines.
- **No syllabus?** `topics_from_notes()` builds topics from the notes' own section headings; keywords are the words frequent in that section but rare elsewhere (TF × IDF).
- Topic ids are preserved across re-uploads, so quiz history survives.
- `map_past_questions()` indexes each topic (name, keywords and its evidence text) and assigns every past-paper question to the best-matching topic; `exam_freq` is the count.

### 4. Quiz generation

- `allocate()` decides how many questions each topic gets (see [maths](#diagnosis-maths)).
- With AI, `llm.generate_questions()` receives, per topic, only that topic's retrieved passages and must return JSON where every question cites a `passage_id` and the exact supporting sentence. One question is a short answer if there are at least 3 topics.
- `validate_generated()` throws away anything malformed or citing a passage that wasn't retrieved for that topic.
- `offline_questions()` fills the remainder: it picks a sentence containing a **bold key term** (or a high-IDF fallback term), blanks it out, and uses key terms from other topics as distractors. It avoids reusing the same sentence/concept from earlier quizzes.
- The answer, evidence and passage are stored server-side and **never sent to the browser** until submission.

### 5. Marking

- **MCQ:** exact (normalised) match. Feedback from the model, or offline: *"Not quite — you chose X, but the answer is Y. The source says: '…'"*
- **Short answer:** the model grades 0 / 0.5 / 1 against the passage; offline, keyword overlap with the model answer (≥60% → 1, ≥30% → 0.5).
- Per topic, `correct`, `total` and the **missed concepts** are saved to `topic_results`.

### 6. Gap report and revision plan

See [Diagnosis maths](#diagnosis-maths). The plan is regenerated after every submission and compared with the previous one to list changes such as `Stacks: weak → medium (rank #1 → #4, 60 → 25 min)`.

### 7. Explain a topic

1. Retrieve the top 4 chunks with BM25.
2. **Refuse before calling any model** if the top score is below 1.5, or if the question's *subject words* aren't covered (see [safeguards](#grounding-safeguards)).
3. With AI: `llm.explain_topic()` answers from the numbered passages only, and may reply `NOT_IN_MATERIAL`, which is also turned into a refusal.
4. Offline: the best-matching sentences are stitched together, each with its `[n]` citation.
5. The UI shows the answer and the retrieved evidence side by side.

---

## Diagnosis maths

All of this is deterministic Python in `engine.py`.

**Mastery** — recency-weighted accuracy per topic. Each older attempt counts half as much as the next:

```
weight(attempt) = 0.5 ^ (number_of_later_quizzes)
mastery = Σ weight × correct / Σ weight × total
```

**Status thresholds**

| Status | Rule |
|---|---|
| Weak | mastery < 50% |
| Medium | 50% ≤ mastery < 80% |
| Strong | mastery ≥ 80% |
| Not tested | no questions answered yet (treated as mastery 0.4 for priority) |

**Priority**

```
priority = 0.65 × (1 − mastery) + 0.35 × exam_freq / max_exam_freq
```

**Question allocation**

- **First quiz:** one question per topic; spare slots (up to the quiz size, default 15) go to the most-examined topics.
- **Later quizzes:** 2 per weak or untested topic, 1 per medium topic, and a single spot-check on one strong topic.

**Revision plan** (`make_plan`, default 5 days × 2 hours, editable in the Plan tab)

- Reserve a re-test block on the last day (`min(20, daily_minutes / 3)` minutes).
- Weight each topic by `status_weight × (0.5 + priority)` with status weights weak 1.0, untested 0.7, medium 0.55, strong 0.12.
- Split the remaining minutes by weight, rounded to 5 minutes, with minimums of 30 (weak), 20 (untested/medium) and 10 (strong). If minimums overflow the budget, the lowest-priority topics are trimmed first.
- Schedule by **interleaving**: each day walks the topics in priority order, giving each at most one block of ≤ 60 minutes, so weak topics recur across days instead of one marathon.
- Each block lists **Read / Skim** (exact sections), **Focus on** (missed concepts) and **Practise past-paper Q** (1–2 mapped questions).

---

## Grounding safeguards

| Safeguard | How |
|---|---|
| Passages only | The model is given only retrieved passages and told to use nothing else (`GROUNDING_RULES` in `llm.py`). |
| Citations can't be invented | Every generated question must cite a `passage_id` retrieved **for that topic**; otherwise it's discarded. Citation text shown in the UI is always the stored chunk label, never model output. |
| Refuse before generating | `engine.explain` checks retrieval *before* any model call. It measures, for the **best single passage**, the share of the question's subject words it contains, weighted by rarity (IDF). Words never seen in the material get the highest weight, and framing words ("explain", "role", "function", …) are ignored. Coverage below 60% → refusal. |
| Model can refuse too | The explain prompt allows `NOT_IN_MATERIAL`, which becomes a refusal. |
| Side-by-side evidence | The Explain screen shows the answer next to the passages it came from. |

Example (demo material = Data Structures):

| Question | Result |
|---|---|
| How does binary search work? | Answered from `4.8 Searching`, cited |
| What is a collision in hashing? | Answered from `4.12 Hashing`, cited |
| What is photosynthesis? | Refused — not in the material |
| Who won the 2018 football world cup? | Refused |

---

## AI status and offline mode

```mermaid
stateDiagram-v2
    [*] --> Probing: server starts
    Probing --> Online: test call succeeds
    Probing --> Offline_NoKey: no key configured
    Online --> Paused_Credits: 402 out of credits
    Online --> Paused_Rate: 429 / 413 limit hit on every model
    Online --> Disabled: 401 key rejected
    Paused_Credits --> Online: retry after 10 min succeeds
    Paused_Rate --> Online: retry after 60 s succeeds
    Disabled --> [*]: fix .env and restart
```

- At startup the server makes one tiny test call (`llm.probe()`), so the status is correct before anyone uses the app. A call refused for missing credits costs nothing.
- The sidebar chip shows **AI: Groq · openai/gpt-oss-120b** (green), or **AI: offline mode** with the reason, e.g. *Out of Hugging Face credits* (amber). Hovering shows how to fix it.
- The chip refreshes every 60 seconds and right after any quiz or explain request; a toast announces when the AI drops out or comes back.
- Models that an account can't use (404, "not supported", "not a chat model") are remembered and skipped.
- Whatever happens, every feature keeps working through the offline generators.

---

## REST API reference

All endpoints return JSON. Everything except login/register/demo requires the session cookie set by login.

### Auth

| Method | Path | Body | Returns |
|---|---|---|---|
| `POST` | `/api/register` | `{name, email, password (≥ 6 chars), load_sample}` | `{user}` and logs in. `load_sample: true` copies the demo material. |
| `POST` | `/api/login` | `{email, password}` | `{user}`, or `401 {error}` |
| `POST` | `/api/logout` | — | `{ok}` |
| `GET` | `/api/me` | — | `{user, ai}` — `ai` is the status object below |
| `GET` | `/api/ai-status` | — | `{mode, model, provider, reason, error}` |
| `GET` | `/demo` | `?view=<tab>` optional | Logs in as the demo user and redirects to `/app` |

### Materials and topics

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/api/documents` | — | `{documents: [{id, title, doc_type, created, chunks, questions}]}` |
| `POST` | `/api/upload` | multipart: `doc_type` (`syllabus`/`textbook`/`notes`/`past_paper`), `files[]` and/or `title` + `text` | `{added: [doc ids]}` |
| `DELETE` | `/api/documents/{id}` | — | `{ok}` (re-maps past questions) |
| `GET` | `/api/topic-map` | — | `{units: [{unit, topics: [{id, name, keywords, exam_freq, sources, past_questions}]}], unmapped_past_questions}` |
| `POST` | `/api/topic-map/from-notes` | `{doc_ids: [..]}` | `{topics: n}` — topics from note headings |

### Quiz, diagnosis and plan

| Method | Path | Body | Returns |
|---|---|---|---|
| `POST` | `/api/quiz` | `{max_questions}` (3–20, default 15) | `{quiz_id, mode, questions: [{id, topic, type, question, options, citation, concept}]}` |
| `POST` | `/api/quiz/{id}/submit` | `{answers: {"<question id>": "<answer>"}}` | `{quiz_id, score, results: [...], plan}` |
| `GET` | `/api/quizzes` | — | `{quizzes: [{id, created, score, mode, submitted}]}` |
| `GET` | `/api/quiz/{id}/results` | — | Stored results of a submitted quiz |
| `GET` | `/api/gap-report` | — | `{summary: {weak, medium, strong, untested}, topics: [{topic, status, mastery, priority, reason, missed_concepts, exam_freq}]}` |
| `GET` | `/api/plan` | — | `{plan, settings}` — latest plan (built if none) |
| `POST` | `/api/plan` | `{days (1–60), hours (0.25–12)}` | Saves settings and rebuilds the plan |
| `POST` | `/api/explain` | `{question}` | `{answer, sources: [{n, cite, text, score}], mode}` — `mode` is the provider, `extractive` or `refused` |
| `GET` | `/api/progress` | — | `{attempts, topics, highlights}` |

---

## Data model

SQLite, one file, every row scoped by `user_id`.

```mermaid
erDiagram
    users ||--o{ documents : uploads
    users ||--o{ topics : has
    users ||--o{ quizzes : takes
    users ||--o{ plans : gets
    users ||--o| settings : has
    documents ||--o{ chunks : "split into"
    documents ||--o{ past_questions : "split into"
    topics ||--o{ past_questions : "mapped to"
    quizzes ||--o{ topic_results : produces
    topics ||--o{ topic_results : "scored in"

    users { int id PK
        text email
        text name
        text pw_hash }
    documents { int id PK
        int user_id
        text title
        text doc_type
        text created }
    chunks { int id PK
        int user_id
        int doc_id
        text section
        int page
        text text }
    topics { int id PK
        int user_id
        text unit
        text name
        text keywords
        int exam_freq
        int position }
    past_questions { int id PK
        int user_id
        int doc_id
        text text
        int topic_id
        real match_score }
    quizzes { int id PK
        int user_id
        text created
        text questions
        text results
        int submitted
        real score
        text mode }
    topic_results { int quiz_id
        int user_id
        int topic_id
        real correct
        int total
        text missed_concepts }
    settings { int user_id PK
        int days
        real hours
        text exam_date }
    plans { int id PK
        int user_id
        text created
        int based_on_quiz
        text plan }
```

`questions`, `results`, `keywords`, `missed_concepts` and `plan` are JSON stored as text. Passwords are hashed with Werkzeug.

---

## Project structure

```
intellia/
├── README.md                     ← this file
└── gapfinder/
    ├── app.py                    Flask app: routes, auth, uploads, demo seeding, .env loader
    ├── rag.py                    Retrieval: PDF/text reading, cleaning, chunking, BM25, past-paper splitting
    ├── llm.py                    Generation: provider choice (Claude/Groq/HF), model fallback, prompts, AI status
    ├── engine.py                 Diagnosis: topic map, quiz, grading, gap report, plan, explain, progress
    ├── db.py                     SQLite schema and helpers
    ├── requirements.txt          flask, anthropic, pypdf
    ├── .env                      API keys (git-ignored — create your own)
    ├── gapfinder.db              SQLite data (git-ignored — created on first run)
    ├── sample_data/
    │   ├── cs_syllabus.txt               Data Structures & Algorithms syllabus (demo)
    │   ├── cs_notes_data_structures.txt  Textbook chapter, sections 4.1–4.12 (demo)
    │   ├── cs_test_paper_1.txt           Unit test 1, 10 questions (demo)
    │   ├── cs_test_paper_2.txt           Unit test 2, 12 questions (demo)
    │   ├── syllabus.txt, notes_life_processes.txt, past_paper_2024/2025.txt   Class 10 Biology set
    │   └── hve_unit3_syllabus.txt        GE3791 Human Values & Ethics, Unit III syllabus
    ├── vercel.json               Vercel rewrites: / → landing page, /app → app shell
    ├── .vercelignore             Keeps .env, the database and docs out of Vercel uploads
    ├── public/static/            Front end (served at /static/… — by Vercel's CDN online, by Flask locally)
    │   ├── index.html            App shell (login + sidebar + main)
    │   ├── app.js                Single-page app: router, step locking, views, AI chip
    │   ├── style.css             App styles (light/dark, responsive)
    │   ├── landing.html          Marketing/landing page
    │   └── assets/               Design-system CSS/JS, icons, diagrams for the landing page
    └── docs/screenshots/         Images used in this README
```

---

## Writing your own material

Plain text works best; PDFs with selectable text work too (scanned PDFs need OCR first).

**Syllabus** — units, then one topic per line with keywords after a colon:

```text
Unit 1: Linear Data Structures
- Stacks: push, pop, LIFO, overflow, underflow
- Queues: enqueue, dequeue, FIFO, circular queue
```

**Textbook / notes** — use headings so citations are precise, and **bold** the key terms (offline questions are built around bold terms):

```markdown
# Chapter 4: Data Structures
## 4.3 Stacks
A **stack** follows the **LIFO** principle ...
```

**Past papers / test papers** — one numbered question per line; marks are optional:

```text
Q1. Explain push and pop operations on a stack. [3 marks]
Q2. Why is a circular queue better than a simple queue? [2 marks]
```

---

## Demo account and sample data

`demo@gapfinder.ai` / `demo123` (or just open `/demo`).

The demo is seeded with a **Data Structures and Algorithms** course:

| File | Type | Contents |
|---|---|---|
| `cs_syllabus.txt` | Syllabus | 4 units, 12 topics: arrays, linked lists, stacks, queues, binary trees, BSTs, graphs, searching, simple sorting, efficient sorting, time complexity, hashing |
| `cs_notes_data_structures.txt` | Textbook | Chapter 4, one section per topic (4.1–4.12) |
| `cs_test_paper_1.txt` | Past paper | 10 questions |
| `cs_test_paper_2.txt` | Past paper | 12 questions |

All 22 test questions map to topics. New accounts can tick *"Start with the sample computer science material"* to get the same set. To reset the demo completely, stop the server, delete `gapfinder.db` and start it again.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Sidebar says **AI: offline mode – no API key** | No key in `gapfinder/.env`. Add `GROQ_API_KEY=...` and restart. |
| **Out of Hugging Face credits** | The HF account has no inference credits (HTTP 402). Buy credits / PRO, or switch to Groq's free tier. The app retries every 10 minutes. |
| **Groq free limit reached** | That minute's or day's free quota is used; the app tries the next model, then retries after 60 s. |
| **Key rejected** | The key is wrong or revoked (HTTP 401). Create a new one, update `.env`, restart. |
| Questions look like *"Fill in the blank: …"* | That's offline mode. Add an AI key for richer MCQ and short-answer questions. |
| "No text found in file.pdf" | The PDF is a scanned image. Run OCR first or paste the text. |
| A step in the sidebar is greyed out | Finish the step before it (see the unlock table above). |
| Explain refuses a question you think is covered | Use the wording your notes use (e.g. the notes say "luke warm", not "lukewarm"). |
| Port 5000 is busy | `PORT=5001 python app.py` (PowerShell: `$env:PORT=5001; python app.py`). |

---

## Limitations and future scope

**Current limitations**

- Development server (Flask's built-in); use a WSGI server such as gunicorn or waitress for real deployments, and set `GAPFINDER_SECRET` to a long random value (the default session secret is only for local use).
- BM25 is lexical: synonyms and different spellings can miss. Embedding-based retrieval would help.
- Scanned PDFs need OCR before upload.
- Offline questions are fill-in-the-blank only.

**Future scope**

- Teacher view with class-level analytics (an aggregate over `topic_results`), parent views.
- Multiple subjects per student, spaced-repetition reminders, exam-date-aware plans.
- LMS integration (Google Classroom, Moodle).
- Embedding search and OCR for scanned notes.
