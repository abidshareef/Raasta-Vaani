import io
import json
import math
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


VERSION = "0.1.0"
RULE_VERSION = "DEMO-2026.1"
FIELDS = (
    "existing_vehicle_number",
    "replacement_vehicle_number",
    "ewb_number",
    "location",
    "breakdown_reason",
    "remaining_distance_km",
)
FIELD_LABELS = {
    "existing_vehicle_number": "existing vehicle",
    "replacement_vehicle_number": "replacement vehicle",
    "ewb_number": "E-Way Bill number",
    "location": "breakdown location",
    "breakdown_reason": "breakdown reason",
    "remaining_distance_km": "remaining distance",
}
VEHICLE_PATTERN = re.compile(
    r"^[A-Z]{2}\s?\d{1,2}\s?(?:[A-Z]{1,3}\s?)?\d{1,4}$", re.IGNORECASE
)
VEHICLE_IN_TEXT = re.compile(
    r"\b[A-Z]{2}\s?\d{1,2}\s?(?:[A-Z]{1,3}\s?)?\d{1,4}\b", re.IGNORECASE
)
EWB_IN_TEXT = re.compile(r"\b\d{12}\b")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def db_path() -> Path:
    path = Path(os.getenv("DATABASE_PATH", "./data/raastavaani.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(db_path(), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database() -> None:
    with connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS driver_sessions (
                id TEXT PRIMARY KEY,
                driver_name TEXT,
                language TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES driver_sessions(id),
                role TEXT NOT NULL,
                original_text TEXT NOT NULL,
                normalized_text TEXT NOT NULL,
                language TEXT NOT NULL,
                voice_provider TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workflow_cases (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES driver_sessions(id),
                workflow_type TEXT NOT NULL,
                current_state TEXT NOT NULL,
                existing_vehicle_number TEXT,
                replacement_vehicle_number TEXT,
                ewb_number TEXT,
                location TEXT,
                breakdown_reason TEXT,
                remaining_distance_km REAL,
                field_confidence_json TEXT NOT NULL,
                confirmed_fields_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workflow_events (
                id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL REFERENCES workflow_cases(id),
                previous_state TEXT,
                next_state TEXT NOT NULL,
                event_type TEXT NOT NULL,
                event_payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS demo_ewb_records (
                id TEXT PRIMARY KEY,
                ewb_number TEXT NOT NULL UNIQUE,
                vehicle_number TEXT NOT NULL,
                valid_from TEXT NOT NULL,
                valid_until TEXT NOT NULL,
                remaining_distance_km REAL NOT NULL,
                demo_status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS simulation_transactions (
                id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL REFERENCES workflow_cases(id),
                idempotency_key TEXT NOT NULL UNIQUE,
                transaction_type TEXT NOT NULL,
                status TEXT NOT NULL,
                request_payload_json TEXT NOT NULL,
                response_payload_json TEXT NOT NULL,
                report_path TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_logs (
                id TEXT PRIMARY KEY,
                session_id TEXT REFERENCES driver_sessions(id),
                case_id TEXT REFERENCES workflow_cases(id),
                action TEXT NOT NULL,
                actor TEXT NOT NULL,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_cases_session ON workflow_cases(session_id);
            CREATE INDEX IF NOT EXISTS idx_cases_state ON workflow_cases(current_state);
            CREATE INDEX IF NOT EXISTS idx_events_case ON workflow_events(case_id);
            CREATE INDEX IF NOT EXISTS idx_transactions_case ON simulation_transactions(case_id);
            CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at);
            """
        )
        connection.execute(
            """INSERT OR IGNORE INTO demo_ewb_records
               (id, ewb_number, vehicle_number, valid_from, valid_until,
                remaining_distance_km, demo_status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(uuid.uuid4()),
                "123456789012",
                "TS09AB1234",
                (utc_now() - timedelta(days=1)).isoformat(),
                (utc_now() + timedelta(days=1)).isoformat(),
                250.0,
                "SYNTHETIC",
                utc_now().isoformat(),
            ),
        )


def row_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def normalize_vehicle(value: str) -> str:
    return re.sub(r"\s+", "", value).upper()


def missing_fields(case: sqlite3.Row | dict) -> list[str]:
    missing = []
    for field in FIELDS:
        value = case[field]
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field)
    return missing


def extract_entities(text: str, field: str | None = None) -> dict[str, str | float]:
    entities: dict[str, str | float] = {}
    source = text.strip()
    if not source:
        return entities

    if field in FIELDS:
        if field in ("existing_vehicle_number", "replacement_vehicle_number"):
            candidate = normalize_vehicle(source)
            entities[field] = candidate
        elif field == "ewb_number":
            entities[field] = re.sub(r"\D", "", source)
        elif field == "remaining_distance_km":
            match = re.search(r"-?\d{1,12}(?:[.,]\d{1,3})?", source)
            if match:
                entities[field] = float(match.group().replace(",", "."))
        else:
            entities[field] = source

    vehicle_matches = [normalize_vehicle(item) for item in VEHICLE_IN_TEXT.findall(source)]
    if vehicle_matches and field not in (
        "existing_vehicle_number",
        "replacement_vehicle_number",
    ):
        if "existing_vehicle_number" not in entities:
            entities["existing_vehicle_number"] = vehicle_matches[0]
        if len(vehicle_matches) > 1 and "replacement_vehicle_number" not in entities:
            entities["replacement_vehicle_number"] = vehicle_matches[1]

    ewb_match = EWB_IN_TEXT.search(source)
    if ewb_match and "ewb_number" not in entities:
        entities["ewb_number"] = ewb_match.group()

    distance_match = re.search(
        r"(-?\d{1,12}(?:[.,]\d{1,3})?)\s{0,10}"
        r"(?:km|kms|kilometers|kilometres)\b",
        source,
        re.IGNORECASE,
    )
    if distance_match and "remaining_distance_km" not in entities:
        entities["remaining_distance_km"] = float(
            distance_match.group(1).replace(",", ".")
        )

    location_match = re.search(
        r"\b(?:location|at|near|place)\b\s*[:=-]?\s*([^,.;]+)|"
        r"(?:స్థలం|जगह)\s*[:=-]?\s*([^,.;]+)",
        source,
        re.IGNORECASE,
    )
    if location_match and "location" not in entities:
        entities["location"] = next(
            group.strip() for group in location_match.groups() if group
        )

    reason_terms = {
        "tyre damage": ("tyre", "tire", "puncture", "टायर", "టైర్"),
        "engine issue": ("engine", "ఇంజిన్", "इंजन"),
        "mechanical failure": ("mechanical", "breakdown", "యాంత్రిక", "खराब"),
        "accident": ("accident", "crash", "दुर्घटना", "ప్రమాదం"),
        "traffic delay": ("traffic", "ట్రాఫిక్", "यातायात"),
        "natural calamity": ("flood", "storm", "వర్షం", "बाढ़"),
    }
    if "breakdown_reason" not in entities:
        lowered = source.casefold()
        for reason, words in reason_terms.items():
            if any(word.casefold() in lowered for word in words):
                entities["breakdown_reason"] = reason
                break

    return entities


def validate_case(case: sqlite3.Row | dict) -> dict:
    errors = []
    missing = missing_fields(case)
    for field in missing:
        errors.append(f"{FIELD_LABELS[field]} is required")
    for field in ("existing_vehicle_number", "replacement_vehicle_number"):
        value = case[field]
        if value and not VEHICLE_PATTERN.fullmatch(value):
            errors.append(f"{FIELD_LABELS[field]} has an invalid registration format")
    if case["ewb_number"] and not re.fullmatch(r"\d{12}", case["ewb_number"]):
        errors.append("E-Way Bill number must contain 12 digits")
    distance = case["remaining_distance_km"]
    if distance is not None:
        try:
            numeric_distance = float(distance)
            if not math.isfinite(numeric_distance):
                raise ValueError
            if numeric_distance < 0:
                errors.append("Remaining distance cannot be negative")
        except (TypeError, ValueError):
            errors.append("Remaining distance must be a valid number")
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": ["GST rules are simulated only; no government service is contacted."],
        "missing_fields": missing,
        "requires_confirmation": not errors,
    }


def add_event(
    connection: sqlite3.Connection,
    case_id: str,
    previous_state: str | None,
    next_state: str,
    event_type: str,
    payload: dict,
) -> None:
    connection.execute(
        """INSERT INTO workflow_events
           (id, case_id, previous_state, next_state, event_type, event_payload_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            str(uuid.uuid4()),
            case_id,
            previous_state,
            next_state,
            event_type,
            json.dumps(payload),
            utc_now().isoformat(),
        ),
    )


def audit(
    connection: sqlite3.Connection,
    session_id: str | None,
    case_id: str | None,
    action: str,
    details: dict,
) -> None:
    connection.execute(
        """INSERT INTO audit_logs
           (id, session_id, case_id, action, actor, details_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            str(uuid.uuid4()),
            session_id,
            case_id,
            action,
            "driver",
            json.dumps(details),
            utc_now().isoformat(),
        ),
    )


def language_response(language: str, english: str) -> str:
    translations = {
        "hi": {
            "Details saved. Review them and confirm before the simulated update.": "जानकारी सहेज ली गई है। कृपया समीक्षा करके सिम्युलेटेड अपडेट की पुष्टि करें।",
            "Please provide the missing details.": "कृपया बाकी जानकारी दें।",
            "The workflow was cancelled.": "यह प्रक्रिया रद्द कर दी गई है।",
        },
        "te": {
            "Details saved. Review them and confirm before the simulated update.": "వివరాలు సేవ్ అయ్యాయి. అనుకరణ నవీకరణకు ముందు సమీక్షించి నిర్ధారించండి.",
            "Please provide the missing details.": "దయచేసి మిగిలిన వివరాలు ఇవ్వండి.",
            "The workflow was cancelled.": "ఈ ప్రక్రియ రద్దు చేయబడింది.",
        },
    }
    return translations.get(language, {}).get(english, english)


def create_pdf(transaction: dict, case: dict) -> bytes:
    output = io.BytesIO()
    document = canvas.Canvas(output, pagesize=A4)
    width, height = A4
    document.setTitle("RaastaVaani simulated breakdown report")
    document.setFont("Helvetica-Bold", 20)
    document.drawString(48, height - 58, "RaastaVaani")
    document.setFont("Helvetica-Bold", 12)
    document.drawString(48, height - 92, "SIMULATED LOGISTICS WORKFLOW REPORT")
    document.setFont("Helvetica", 10)
    lines = [
        ("Simulation reference", transaction["simulation_reference"]),
        ("Case reference", case["id"]),
        ("Transaction type", transaction["transaction_type"]),
        ("Status", "SIMULATED — NOT SUBMITTED TO GSTN"),
        ("Existing vehicle", case["existing_vehicle_number"]),
        ("Replacement vehicle", case["replacement_vehicle_number"]),
        ("E-Way Bill number", case["ewb_number"]),
        ("Breakdown location", case["location"]),
        ("Breakdown reason", case["breakdown_reason"]),
        ("Remaining distance (km)", str(case["remaining_distance_km"])),
        ("Rule version", RULE_VERSION),
        ("Generated at (UTC)", transaction["created_at"]),
    ]
    y = height - 130
    for label, value in lines:
        document.setFont("Helvetica-Bold", 10)
        document.drawString(48, y, f"{label}:")
        document.setFont("Helvetica", 10)
        document.drawString(190, y, str(value)[:75])
        y -= 25
    document.setFont("Helvetica-Oblique", 9)
    document.drawString(
        48, y - 10, "This demonstration is not a GST filing or legal approval."
    )
    document.save()
    return output.getvalue()


class SessionRequest(BaseModel):
    language: Literal["hi", "te", "en"] = "en"
    driver_name: str | None = Field(default=None, max_length=100)


class StartWorkflowRequest(BaseModel):
    consignment_reference: str | None = Field(default=None, max_length=100)


class MessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    language: Literal["hi", "te", "en"]
    input_mode: Literal["text", "browser", "demo"] = "text"
    case_id: str | None = None
    field: Literal[
        "existing_vehicle_number",
        "replacement_vehicle_number",
        "ewb_number",
        "location",
        "breakdown_reason",
        "remaining_distance_km",
    ] | None = None


class ConfirmRequest(BaseModel):
    confirmed: bool
    confirmed_fields: list[str] = Field(default_factory=list)
    corrections: dict[str, str] = Field(default_factory=dict)


class ExecuteRequest(BaseModel):
    action_type: Literal["PART_B_UPDATE", "EXTENSION_CHECK"] = "PART_B_UPDATE"
    user_confirmation: bool
    confirmation_timestamp: datetime | None = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="RaastaVaani API", version=VERSION, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Idempotency-Key"],
)


@app.get("/health")
def health() -> dict:
    with connect() as connection:
        connection.execute("SELECT 1")
    return {"status": "ok", "version": VERSION, "database": "sqlite", "voice_provider": "browser/demo"}


@app.get("/api/v1/capabilities")
def capabilities() -> dict:
    return {
        "supported_languages": ["hi", "te", "en"],
        "available_voice_providers": ["browser-native", "demo"],
        "bhashini_configured": False,
        "demo_mode": os.getenv("ENABLE_DEMO_MODE", "true").lower() == "true",
        "workflow_types": ["breakdown"],
        "output_formats": ["pdf"],
    }


@app.post("/api/v1/sessions")
def create_session(request: SessionRequest) -> dict:
    now = utc_now().isoformat()
    session_id = str(uuid.uuid4())
    with connect() as connection:
        connection.execute(
            """INSERT INTO driver_sessions (id, driver_name, language, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (session_id, request.driver_name, request.language, "ACTIVE", now, now),
        )
        audit(connection, session_id, None, "SESSION_STARTED", {"language": request.language})
    return {
        "session_id": session_id,
        "status": "ACTIVE",
        "language": request.language,
        "created_at": now,
    }


@app.get("/api/v1/sessions/{session_id}")
def get_session(session_id: str) -> dict:
    with connect() as connection:
        session = connection.execute(
            "SELECT * FROM driver_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if session is None:
            raise HTTPException(404, "Session not found")
        case = connection.execute(
            """SELECT * FROM workflow_cases WHERE session_id = ?
               ORDER BY created_at DESC LIMIT 1""",
            (session_id,),
        ).fetchone()
    return {"session": row_dict(session), "active_workflow": row_dict(case)}


@app.post("/api/v1/sessions/{session_id}/workflows/breakdown")
def start_breakdown(session_id: str, request: StartWorkflowRequest) -> dict:
    now = utc_now().isoformat()
    case_id = str(uuid.uuid4())
    with connect() as connection:
        session = connection.execute(
            "SELECT * FROM driver_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if session is None:
            raise HTTPException(404, "Session not found")
        connection.execute(
            """INSERT INTO workflow_cases
               (id, session_id, workflow_type, current_state, field_confidence_json,
                confirmed_fields_json, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                case_id,
                session_id,
                "BREAKDOWN",
                "COLLECTING_DETAILS",
                "{}",
                "[]",
                now,
                now,
            ),
        )
        add_event(connection, case_id, "IDLE", "COLLECTING_DETAILS", "WORKFLOW_STARTED", {})
        audit(
            connection,
            session_id,
            case_id,
            "BREAKDOWN_WORKFLOW_STARTED",
            {"consignment_reference": request.consignment_reference},
        )
    return {
        "case_id": case_id,
        "state": "COLLECTING_DETAILS",
        "next_question": language_response(session["language"], "Please provide the missing details."),
        "missing_fields": list(FIELDS),
    }


@app.post("/api/v1/sessions/{session_id}/messages")
def send_message(session_id: str, request: MessageRequest) -> dict:
    now = utc_now().isoformat()
    with connect() as connection:
        session = connection.execute(
            "SELECT * FROM driver_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if session is None:
            raise HTTPException(404, "Session not found")
        if session["status"] != "ACTIVE":
            raise HTTPException(409, "Session is not active")
        case = None
        if request.case_id:
            case = connection.execute(
                "SELECT * FROM workflow_cases WHERE id = ? AND session_id = ?",
                (request.case_id, session_id),
            ).fetchone()
        else:
            case = connection.execute(
                """SELECT * FROM workflow_cases WHERE session_id = ?
                   ORDER BY created_at DESC LIMIT 1""",
                (session_id,),
            ).fetchone()
        if case is None:
            raise HTTPException(404, "Breakdown workflow not found")
        if case["current_state"] in ("COMPLETED", "CANCELLED"):
            raise HTTPException(409, "Workflow is already complete or cancelled")

        normalized = " ".join(request.text.strip().split())
        entities = extract_entities(normalized, request.field)
        values = {field: case[field] for field in FIELDS}
        confidence = json.loads(case["field_confidence_json"])
        for field, value in entities.items():
            values[field] = value
            confidence[field] = 0.98 if request.input_mode == "text" else 0.86
        assignments = ", ".join(f"{field} = ?" for field in entities)
        if assignments:
            connection.execute(
                f"""UPDATE workflow_cases SET {assignments},
                    field_confidence_json = ?, confirmed_fields_json = '[]',
                    current_state = 'COLLECTING_DETAILS', updated_at = ? WHERE id = ?""",
                (*entities.values(), json.dumps(confidence), now, case["id"]),
            )
        current = connection.execute(
            "SELECT * FROM workflow_cases WHERE id = ?", (case["id"],)
        ).fetchone()
        missing = missing_fields(current)
        state = "AWAITING_CLARIFICATION" if missing else "AWAITING_USER_CONFIRMATION"
        previous = case["current_state"]
        connection.execute(
            "UPDATE workflow_cases SET current_state = ?, updated_at = ? WHERE id = ?",
            (state, now, case["id"]),
        )
        add_event(
            connection,
            case["id"],
            previous,
            state,
            "MESSAGE_RECEIVED",
            {"intent": "REPORT_BREAKDOWN", "entities": entities},
        )
        connection.execute(
            """INSERT INTO conversations
               (id, session_id, role, original_text, normalized_text, language,
                voice_provider, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(uuid.uuid4()),
                session_id,
                "driver",
                request.text,
                normalized,
                request.language,
                request.input_mode,
                now,
            ),
        )
        assistant = (
            "Details saved. Review them and confirm before the simulated update."
            if not missing
            else "Please provide the missing details."
        )
        connection.execute(
            """INSERT INTO conversations
               (id, session_id, role, original_text, normalized_text, language,
                voice_provider, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(uuid.uuid4()),
                session_id,
                "assistant",
                assistant,
                assistant,
                request.language,
                "application",
                now,
            ),
        )
        audit(connection, session_id, case["id"], "MESSAGE_PROCESSED", {"intent": "REPORT_BREAKDOWN"})
    return {
        "message_id": str(uuid.uuid4()),
        "recognized_intent": "REPORT_BREAKDOWN",
        "intent_confidence": 0.98,
        "extracted_entities": entities,
        "field_confidence": confidence,
        "workflow_state": state,
        "assistant_response": language_response(request.language, assistant),
        "next_question": FIELD_LABELS[missing[0]] if missing else None,
        "missing_fields": missing,
        "requires_confirmation": not missing,
    }


@app.post("/api/v1/workflows/{case_id}/validate")
def validate_workflow(case_id: str) -> dict:
    with connect() as connection:
        case = connection.execute(
            "SELECT * FROM workflow_cases WHERE id = ?", (case_id,)
        ).fetchone()
        if case is None:
            raise HTTPException(404, "Workflow not found")
    return validate_case(case)


@app.post("/api/v1/workflows/{case_id}/confirm")
def confirm_workflow(case_id: str, request: ConfirmRequest) -> dict:
    now = utc_now().isoformat()
    with connect() as connection:
        case = connection.execute(
            "SELECT * FROM workflow_cases WHERE id = ?", (case_id,)
        ).fetchone()
        if case is None:
            raise HTTPException(404, "Workflow not found")
        if case["current_state"] in ("COMPLETED", "CANCELLED"):
            raise HTTPException(409, "Workflow is already complete or cancelled")
        if request.corrections:
            invalid = set(request.corrections) - set(FIELDS)
            if invalid:
                raise HTTPException(422, "Unknown correction field")
            corrections = dict(request.corrections)
            for field, value in corrections.items():
                if field in ("existing_vehicle_number", "replacement_vehicle_number"):
                    corrections[field] = normalize_vehicle(value)
                elif field == "remaining_distance_km":
                    try:
                        numeric_distance = float(value)
                    except ValueError as error:
                        raise HTTPException(422, "Remaining distance must be a valid number") from error
                    if not math.isfinite(numeric_distance) or numeric_distance < 0:
                        raise HTTPException(422, "Remaining distance must be nonnegative")
                    corrections[field] = numeric_distance
            connection.execute(
                """UPDATE workflow_cases SET existing_vehicle_number = ?,
                   replacement_vehicle_number = ?, ewb_number = ?, location = ?,
                   breakdown_reason = ?, remaining_distance_km = ? WHERE id = ?""",
                tuple(corrections.get(field, case[field]) for field in FIELDS) + (case_id,),
            )
            case = connection.execute(
                "SELECT * FROM workflow_cases WHERE id = ?", (case_id,)
            ).fetchone()
        validation = validate_case(case)
        if not request.confirmed:
            state = "COLLECTING_DETAILS"
            confirmed_fields = []
            response = "Details rejected. Please edit the information."
        elif not validation["valid"]:
            raise HTTPException(422, detail=validation)
        else:
            state = "READY_FOR_SIMULATION"
            confirmed_fields = list(FIELDS)
            response = "Details confirmed. The next action will be simulated."
        previous = case["current_state"]
        connection.execute(
            """UPDATE workflow_cases SET current_state = ?, confirmed_fields_json = ?,
               updated_at = ? WHERE id = ?""",
            (state, json.dumps(confirmed_fields), now, case_id),
        )
        add_event(
            connection,
            case_id,
            previous,
            state,
            "DETAILS_CONFIRMED" if request.confirmed else "DETAILS_REJECTED",
            {"confirmed_fields": confirmed_fields},
        )
        audit(connection, case["session_id"], case_id, "DETAILS_CONFIRMATION", {"confirmed": request.confirmed})
    return {
        "state": state,
        "confirmed": request.confirmed,
        "next_action": "execute-simulation" if request.confirmed else "collect-details",
        "assistant_response": response,
    }


@app.post("/api/v1/workflows/{case_id}/execute-simulation")
def execute_simulation(
    case_id: str,
    request: ExecuteRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict:
    if not idempotency_key or len(idempotency_key) > 200:
        raise HTTPException(400, "A valid Idempotency-Key header is required")
    if not request.user_confirmation or request.confirmation_timestamp is None:
        raise HTTPException(400, "Explicit, timestamped user confirmation is required")
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT * FROM simulation_transactions WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if existing:
            if existing["case_id"] != case_id:
                connection.rollback()
                raise HTTPException(409, "Idempotency key is already associated with another workflow")
            response = json.loads(existing["response_payload_json"])
            connection.commit()
            return response
        case = connection.execute(
            "SELECT * FROM workflow_cases WHERE id = ?", (case_id,)
        ).fetchone()
        if case is None:
            connection.rollback()
            raise HTTPException(404, "Workflow not found")
        confirmed_at = request.confirmation_timestamp
        if confirmed_at.tzinfo is None:
            connection.rollback()
            raise HTTPException(400, "Confirmation timestamp must include a timezone")
        age = (utc_now() - confirmed_at.astimezone(timezone.utc)).total_seconds()
        if age < -30 or age > 300:
            connection.rollback()
            raise HTTPException(400, "Confirmation is stale or invalid; confirm again")
        if case["current_state"] != "READY_FOR_SIMULATION":
            connection.rollback()
            raise HTTPException(409, "Workflow has not been explicitly confirmed")
        validation = validate_case(case)
        if not validation["valid"]:
            connection.rollback()
            raise HTTPException(422, detail=validation)

        created_at = utc_now().isoformat()
        transaction_id = str(uuid.uuid4())
        simulation_reference = f"RV-SIM-{transaction_id[:8].upper()}"
        demo_record = connection.execute(
            "SELECT * FROM demo_ewb_records WHERE ewb_number = ?",
            (case["ewb_number"],),
        ).fetchone()
        simulated_result = {
            "label": "SIMULATED",
            "part_b_update": "Simulated successfully",
            "extension_eligibility": (
                "Estimate available from synthetic fixture; not a legal approval"
                if demo_record
                else "No matching synthetic fixture; eligibility not evaluated"
            ),
            "rule_version": RULE_VERSION,
        }
        transaction = {
            "transaction_id": transaction_id,
            "status": "SIMULATED",
            "simulation_reference": simulation_reference,
            "transaction_type": request.action_type,
            "simulated_result": simulated_result,
            "created_at": created_at,
        }
        report_path = Path(os.getenv("REPORTS_DIR", str(db_path().parent / "reports")))
        report_path.mkdir(parents=True, exist_ok=True)
        report_file = report_path / f"{transaction_id}.pdf"
        pdf = create_pdf(transaction, dict(case))
        report_file.write_bytes(pdf)
        transaction["report_url"] = f"/api/v1/reports/{transaction_id}"
        connection.execute(
            """INSERT INTO simulation_transactions
               (id, case_id, idempotency_key, transaction_type, status, request_payload_json,
                response_payload_json, report_path, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                transaction_id,
                case_id,
                idempotency_key,
                request.action_type,
                "SIMULATED",
                request.model_dump_json(),
                json.dumps(transaction),
                str(report_file),
                created_at,
            ),
        )
        connection.execute(
            "UPDATE workflow_cases SET current_state = 'COMPLETED', updated_at = ? WHERE id = ?",
            (created_at, case_id),
        )
        add_event(
            connection,
            case_id,
            "READY_FOR_SIMULATION",
            "COMPLETED",
            "SIMULATION_COMPLETED",
            {"simulation_reference": simulation_reference},
        )
        audit(connection, case["session_id"], case_id, "SIMULATION_EXECUTED", simulated_result)
        connection.commit()
    return transaction


@app.post("/api/v1/workflows/{case_id}/cancel")
def cancel_workflow(case_id: str) -> dict:
    now = utc_now().isoformat()
    with connect() as connection:
        case = connection.execute(
            "SELECT * FROM workflow_cases WHERE id = ?", (case_id,)
        ).fetchone()
        if case is None:
            raise HTTPException(404, "Workflow not found")
        if case["current_state"] in ("COMPLETED", "CANCELLED"):
            raise HTTPException(409, "Workflow is already complete or cancelled")
        previous = case["current_state"]
        connection.execute(
            "UPDATE workflow_cases SET current_state = 'CANCELLED', updated_at = ? WHERE id = ?",
            (now, case_id),
        )
        connection.execute(
            "UPDATE driver_sessions SET status = 'CANCELLED', updated_at = ? WHERE id = ?",
            (now, case["session_id"]),
        )
        add_event(connection, case_id, previous, "CANCELLED", "WORKFLOW_CANCELLED", {})
        audit(connection, case["session_id"], case_id, "WORKFLOW_CANCELLED", {})
        session = connection.execute(
            "SELECT language FROM driver_sessions WHERE id = ?", (case["session_id"],)
        ).fetchone()
    return {
        "state": "CANCELLED",
        "assistant_response": language_response(session["language"], "The workflow was cancelled."),
    }


@app.get("/api/v1/workflows/{case_id}")
def get_workflow(case_id: str) -> dict:
    with connect() as connection:
        case = connection.execute(
            "SELECT * FROM workflow_cases WHERE id = ?", (case_id,)
        ).fetchone()
        if case is None:
            raise HTTPException(404, "Workflow not found")
        events = connection.execute(
            "SELECT * FROM workflow_events WHERE case_id = ? ORDER BY created_at",
            (case_id,),
        ).fetchall()
    result = row_dict(case)
    result["field_confidence"] = json.loads(result.pop("field_confidence_json"))
    result["confirmed_fields"] = json.loads(result.pop("confirmed_fields_json"))
    result["transition_history"] = [row_dict(event) for event in events]
    return result


@app.get("/api/v1/fleet/dashboard")
def fleet_dashboard() -> dict:
    with connect() as connection:
        active = connection.execute(
            "SELECT COUNT(*) FROM workflow_cases WHERE current_state NOT IN ('COMPLETED', 'CANCELLED')"
        ).fetchone()[0]
        pending = connection.execute(
            "SELECT COUNT(*) FROM workflow_cases WHERE current_state IN ('AWAITING_CLARIFICATION', 'AWAITING_USER_CONFIRMATION')"
        ).fetchone()[0]
        completed = connection.execute(
            "SELECT COUNT(*) FROM simulation_transactions WHERE status = 'SIMULATED'"
        ).fetchone()[0]
        recent = connection.execute(
            """SELECT c.id, c.current_state, c.location, c.existing_vehicle_number,
                      c.replacement_vehicle_number, c.breakdown_reason, c.created_at,
                      s.driver_name, t.id AS transaction_id
               FROM workflow_cases c JOIN driver_sessions s ON c.session_id = s.id
               LEFT JOIN simulation_transactions t ON t.case_id = c.id
               ORDER BY c.created_at DESC LIMIT 20"""
        ).fetchall()
        distribution = connection.execute(
            "SELECT current_state, COUNT(*) AS count FROM workflow_cases GROUP BY current_state"
        ).fetchall()
    return {
        "total_active_cases": active,
        "pending_cases": pending,
        "completed_simulations": completed,
        "recent_breakdowns": [row_dict(row) for row in recent],
        "status_distribution": {row["current_state"]: row["count"] for row in distribution},
    }


@app.get("/api/v1/fleet/cases")
def list_cases(
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    if page < 1 or page_size < 1 or page_size > 100:
        raise HTTPException(422, "Pagination values are out of range")
    with connect() as connection:
        if status:
            rows = connection.execute(
                """SELECT * FROM workflow_cases WHERE current_state = ?
                   ORDER BY created_at DESC LIMIT ? OFFSET ?""",
                (status, page_size, (page - 1) * page_size),
            ).fetchall()
        else:
            rows = connection.execute(
                """SELECT * FROM workflow_cases ORDER BY created_at DESC
                   LIMIT ? OFFSET ?""",
                (page_size, (page - 1) * page_size),
            ).fetchall()
    return {"page": page, "page_size": page_size, "cases": [row_dict(row) for row in rows]}


@app.get("/api/v1/transactions/{transaction_id}")
def get_transaction(transaction_id: str) -> dict:
    with connect() as connection:
        transaction = connection.execute(
            "SELECT * FROM simulation_transactions WHERE id = ?", (transaction_id,)
        ).fetchone()
    if transaction is None:
        raise HTTPException(404, "Transaction not found")
    result = row_dict(transaction)
    result["response"] = json.loads(result.pop("response_payload_json"))
    result.pop("request_payload_json")
    result.pop("report_path")
    return result


@app.get("/api/v1/reports/{transaction_id}")
def download_report(transaction_id: str) -> Response:
    with connect() as connection:
        transaction = connection.execute(
            "SELECT report_path FROM simulation_transactions WHERE id = ?",
            (transaction_id,),
        ).fetchone()
    if transaction is None or not transaction["report_path"]:
        raise HTTPException(404, "Report not found")
    path = Path(transaction["report_path"]).resolve()
    root = Path(os.getenv("REPORTS_DIR", str(db_path().parent / "reports"))).resolve()
    if path.parent != root or path.suffix != ".pdf" or not path.is_file():
        raise HTTPException(404, "Report not found")
    return Response(
        path.read_bytes(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="raastavaani-{transaction_id}.pdf"'},
    )
