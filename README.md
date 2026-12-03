# Speech to Text: real-time multilingual transcription

![Tests](https://github.com/Komal112-sj/speech-to-txt/actions/workflows/tests.yml/badge.svg)

A web app that transcribes speech **live, word by word, while you talk**. It handles mixed **Hindi and English (Hinglish)**
in the same sentence. Every saved transcription goes into a **relational database**, and a **History dashboard** gives
full CRUD: create, read, update and delete.

**Stack:** Python 3.11+ · FastAPI · SQLAlchemy 2 · WebSockets · SQLite / PostgreSQL / MySQL · vanilla HTML/CSS/JS (no build step)

---

## Features

| | |
|---|---|
| **Real-time transcription** | Interim words show up in grey as you speak and turn final once each phrase is recognised. Includes a mic level meter, a timer and a Space-bar shortcut. |
| **Multilingual / code-switching** | Speak "कल meeting है at 10 AM, please slides ready रखना" and you get back Devanagari for Hindi and Latin script for English. |
| **Two engines** | **Browser** (Web Speech API, no keys needed) and **Server** (Deepgram Nova-3 with `language=multi`, real code-switching between Hindi and English, proxied over a WebSocket so the API key stays on the server). |
| **Language tagging** | Each record stores the languages it contains (`en`, `hi`, `kn`, …). It uses Deepgram's per-word tags when available and Unicode-script detection otherwise. |
| **Persistence** | Saves to any relational DB through SQLAlchemy. SQLite is the default (zero setup), and PostgreSQL/MySQL work by changing one env var. |
| **Dashboard (CRUD)** | Stats cards, search (English or हिंदी), filters by language and engine, sorting, pagination, view/edit dialog, manual create, delete with confirmation, copy, download as `.txt`. |
| **REST API + Swagger** | Fully documented at `/docs`. |
| **Tests** | 12 pytest tests: CRUD, search and filters, stats, validation, language detection, and the WebSocket relay against a fake Deepgram server. They pass on both SQLite and PostgreSQL. |

---

## Quick start

```bash
cd speech-to-text
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                     # optional, defaults work as-is
uvicorn app.main:app --reload
```

Open **http://localhost:8000** in **Chrome or Edge**, allow the microphone and press the mic button.
Saved transcriptions show up under **History** (http://localhost:8000/dashboard). API docs are at http://localhost:8000/docs.

> The browser only allows microphone access on `localhost` or over `https://`. Use HTTPS when you deploy.

### With PostgreSQL (Docker)

```bash
docker compose up --build          # app + Postgres 16, open http://localhost:8000
```

### Turn on the server engine (best for Hinglish)

1. Get a free API key at <https://console.deepgram.com>.
2. Put it in `.env` as `DEEPGRAM_API_KEY=...` and restart.
3. On the Live page, pick **Server · Deepgram nova-3 (multilingual)**. It's selected automatically when a key is set.

---

## How it works

```
                ┌──────────────────────── Browser ────────────────────────┐
                │  Live page (static/live.js)        History (dashboard)  │
                │   ├─ Browser engine: Web Speech API (hi-IN, en-IN, …)   │
                │   └─ Server engine: MediaRecorder → 250 ms webm/opus ───┼──┐
                └───────────────────────────┬─────────────────────────────┘  │ WebSocket /ws/transcribe
                                REST /api/transcriptions                     │  ▲ {type:"transcript", text,
                                            ▼                                ▼  │   is_final, languages}
                ┌────────────────────────── FastAPI ──────────────────────────────┐
                │ routers/transcriptions.py  CRUD + search + stats                │
                │ routers/stream.py          WS relay ──► Deepgram Nova-3          │
                │                                         (model=nova-3,          │
                │                                          language=multi,        │
                │                                          interim_results=true)  │
                │ SQLAlchemy ──► SQLite / PostgreSQL / MySQL  (table: transcriptions)
                └─────────────────────────────────────────────────────────────────┘
```

**Real-time path (server engine):** the browser records mic audio in 250 ms Opus chunks and streams them over a WebSocket.
The server forwards them to Deepgram and sends back compact JSON with the interim/final text and per-word language tags.
When you press stop, the client sends `{"type":"stop"}`. The server turns that into Deepgram's `CloseStream`, so the
last words get flushed before the socket closes.

**Real-time path (browser engine):** the Web Speech API runs with `continuous` and `interimResults` on. Chrome ends a
session after a silence or about a minute, and the app restarts it on its own, so recording keeps going until you stop it.

---

## Database

Table `transcriptions`, created automatically on first start:

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER PK | |
| `title` | VARCHAR(200) | Generated from the first words if left empty |
| `text` | TEXT | Unicode (Devanagari etc.). On MySQL use `utf8mb4` |
| `languages` | VARCHAR(64), indexed | Comma-separated codes, e.g. `hi,en` (most frequent first) |
| `engine` | VARCHAR(20), indexed | `browser` · `deepgram` · `manual` |
| `duration_seconds` | FLOAT | Recording length |
| `word_count` | INTEGER | Recomputed when the text is edited |
| `created_at` / `updated_at` | TIMESTAMP WITH TIME ZONE | Stored and returned in UTC |

Switch databases with `DATABASE_URL`:

```
sqlite:///./transcripts.db
postgresql+psycopg://user:pass@localhost:5432/stt
mysql+pymysql://user:pass@localhost:3306/stt?charset=utf8mb4
```

---

## REST API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/transcriptions` | Create: `{text, title?, engine?, duration_seconds?, languages?}` |
| `GET` | `/api/transcriptions` | List: `?q=&language=hi&engine=&sort=newest\|oldest\|longest&page=1&page_size=10` |
| `GET` | `/api/transcriptions/{id}` | Read one |
| `PUT` | `/api/transcriptions/{id}` | Update `title` and/or `text` (partial, languages re-detected) |
| `DELETE` | `/api/transcriptions/{id}` | Delete (204) |
| `GET` | `/api/transcriptions/stats` | Totals, words, duration, counts per language and engine |
| `GET` | `/api/config` | Which engines are available |
| `WS` | `/ws/transcribe` | Binary audio in, JSON transcripts out |

```bash
curl -X POST localhost:8000/api/transcriptions -H "Content-Type: application/json" \
     -d '{"text":"कल meeting है at 10 AM","title":"Standup"}'
```

---

## Tests

```bash
pytest -q                                                             # SQLite
TEST_DATABASE_URL=postgresql+psycopg://stt:stt@localhost:5432/stt pytest -q   # PostgreSQL
```

GitHub Actions (`.github/workflows/tests.yml`) runs the suite on every push and pull request,
once against SQLite and once against a PostgreSQL 16 service container.

---

## Project structure

```
speech-to-text/
├── app/
│   ├── main.py               FastAPI app, page routes, static files, table creation
│   ├── config.py             Env settings (DATABASE_URL, DEEPGRAM_*)
│   ├── database.py           SQLAlchemy engine/session
│   ├── models.py             Transcription ORM model
│   ├── schemas.py            Pydantic request/response models + validation
│   ├── language.py           Script-based language detection, title, word count
│   └── routers/
│       ├── transcriptions.py CRUD + search + stats
│       └── stream.py         WebSocket relay to Deepgram
├── static/                   index.html (Live), dashboard.html (History), css, js
├── tests/                    pytest suite (API, WS relay with fake upstream)
├── Dockerfile, docker-compose.yml, requirements.txt, .env.example
```

---

## Notes and limitations

- **Browser engine:** Chrome/Edge send audio to their own cloud recogniser, so it needs internet. Firefox and Safari have no
  usable Web Speech API (use the server engine there). Each session recognises one locale, and `hi-IN` copes well with
  English words inside Hindi speech. For real two-way code-switching, use the server engine.
- **Language detection** for the browser engine is based on script. Romanised Hindi ("kya haal hai") counts as English.
  The server engine stores Deepgram's per-word language tags instead.
- **Server engine** streams `audio/webm;codecs=opus` (Chrome, Edge, Firefox).
- No authentication: this is a single-user app. Add auth and a `user_id` column before you deploy it for multiple users.
