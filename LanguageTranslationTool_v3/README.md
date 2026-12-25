# Language Translation Tool
CodeAlpha AI Internship - Task 1

A web application where you type text, pick source and target languages and get the translation instantly.
The back-end calls the **official Google Cloud Translation API** and the **Microsoft Translator API**, and
automatically falls back to a free keyless engine, so the app always works.

## Features
- 70+ languages, **auto-detect** source language (with a "Detected: ..." badge)
- Clean responsive UI with dark mode, language swap, live character counter, `Ctrl+Enter` shortcut, optional auto-translate while typing
- **Copy** button, **text-to-speech** (listen), **voice input**, download result as `.txt`, translate an uploaded `.txt` file
- **Translation history** stored in SQLite (click an item to restore it); identical requests are served from cache without calling the API again
- Provider chain: Google Cloud API -> Microsoft API -> free Google web endpoint -> MyMemory, with retry/backoff on 429/5xx errors and an automatic 2-minute cool-down for any engine that rate-limits you
- Long documents are split into paragraphs/sentences and sent in batches, keeping the original paragraph layout
- Input validation, 20,000 character limit, per-IP rate limiting, JSON error responses
- 29 automated tests (request formats for both official APIs are verified with mocked HTTP)

## Architecture
```
browser (static/index.html, app.js)  --REST/JSON-->  app.py (Flask)
                                                       |
                                                 service.py  (validation, chunking, batching, cache, history, fallback)
                                                       |
                       providers.py:  GoogleCloudProvider | MicrosoftProvider | FreeProvider | MyMemoryProvider
```

## Setup
```bash
pip install -r requirements.txt
cp .env.example .env        # optional: add API keys
python app.py               # open http://127.0.0.1:5000
pytest                      # run tests
```
Without any key the free engine is used. For the official APIs:
1. **Google:** Google Cloud Console -> enable *Cloud Translation API* -> Credentials -> API key -> `GOOGLE_API_KEY=...`
2. **Microsoft:** Azure Portal -> create a *Translator* resource -> Keys and Endpoint -> `MICROSOFT_KEY=...` and `MICROSOFT_REGION=...`

## REST API
| Method | Path | Body |
|---|---|---|
| POST | `/api/translate` | `{"text","source":"auto","target":"ne","provider":""}` |
| POST | `/api/detect` | `{"text"}` |
| POST | `/api/translate-file` | multipart: `file` (.txt), `source`, `target` |
| GET | `/api/languages`, `/api/health`, `/api/history` | |
| DELETE | `/api/history` | |

## Troubleshooting: "You made too many requests"
The keyless Google web endpoint is unofficial and blocks IP addresses that send many requests. The app then
switches to MyMemory automatically (free, ~5,000 characters/day, 50,000 with `MYMEMORY_EMAIL` set in `.env`).
For reliable results use an official API key (see Setup): Microsoft Translator's free F0 tier gives 2 million
characters per month, and Google Cloud Translation gives 500,000 free characters per month.
Repeated identical requests are cached, so re-translating the same text does not use any quota.
