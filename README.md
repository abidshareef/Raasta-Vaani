# RaastaVaani

RaastaVaani is a multilingual, voice-first prototype for one breakdown workflow:
collect vehicle and E-Way Bill details, validate them, get driver confirmation,
and generate a simulated logistics update with a PDF report.

**This is a demonstration only. It does not submit anything to GSTN, provide a
legal eligibility decision, or connect to live vehicle services.**

## Run with Docker

Requirements: Docker Engine and the Docker Compose plugin.

```sh
docker compose up --build -d
```

Open [http://localhost:3000](http://localhost:3000). The API health check is
available at [http://localhost:8000/health](http://localhost:8000/health), and
interactive API documentation at [http://localhost:8000/docs](http://localhost:8000/docs).
No API key or `.env` file is required. SQLite data and generated reports persist
in the `raastavaani-data` Docker volume.

To stop the application, run `docker compose down`. To remove demo data too,
run `docker compose down -v`.

## Local development

Backend, from `backend/`:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Frontend, from `frontend/`:

```sh
npm ci
npm run dev
```

The Vite development server proxies API requests to `http://localhost:8000`.
Run backend tests from `backend/` with `python -m pytest`.

## Voice and languages

The interface supports Hindi, Telugu and English. It uses browser-native speech
recognition when available; the text entry workflow works when browser speech is
unsupported or microphone access is denied. Demo details are explicitly
user-selected. A BHASHINI adapter is not configured in this prototype: the
capabilities endpoint reports its availability without making undocumented
requests or pretending a provider is active.

## Workflow safeguards

- Vehicle registrations and 12-digit E-Way Bill numbers are validated
  deterministically.
- The driver must confirm the collected details and separately authorize the
  simulated execution.
- Execution requires a recent timestamped confirmation and an idempotency key.
- Results, fixture-based extension estimates, and PDF reports are labelled
  simulated; no government service is contacted.
- User audio is not uploaded or persisted. Browser speech is transcribed locally
  where supported.
