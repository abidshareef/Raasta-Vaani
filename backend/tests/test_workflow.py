from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app, extract_entities


def test_extracts_indian_vehicle_ewb_and_reason():
    entities = extract_entities(
        "TS09 AB 1234 replacement TS08 CD 5678 EWB 123456789012 tyre puncture at Hyderabad"
    )
    assert entities["existing_vehicle_number"] == "TS09AB1234"
    assert entities["replacement_vehicle_number"] == "TS08CD5678"
    assert entities["ewb_number"] == "123456789012"
    assert entities["breakdown_reason"] == "tyre damage"
    assert entities["location"] == "Hyderabad"


def test_requires_confirmation_and_prevents_duplicate_execution(tmp_path, monkeypatch):
    database = tmp_path / "test.sqlite3"
    reports = tmp_path / "reports"
    monkeypatch.setenv("DATABASE_PATH", str(database))
    monkeypatch.setenv("REPORTS_DIR", str(reports))
    with TestClient(app) as client:
        session = client.post("/api/v1/sessions", json={"language": "en"}).json()
        started = client.post(
            f"/api/v1/sessions/{session['session_id']}/workflows/breakdown", json={}
        ).json()
        case_id = started["case_id"]
        details = {
            "existing_vehicle_number": "TS09 AB 1234",
            "replacement_vehicle_number": "TS08 CD 5678",
            "ewb_number": "123456789012",
            "location": "Hyderabad",
            "breakdown_reason": "tyre damage",
            "remaining_distance_km": "40",
        }
        for field, text in details.items():
            response = client.post(
                f"/api/v1/sessions/{session['session_id']}/messages",
                json={"text": text, "language": "en", "field": field, "case_id": case_id},
            )
            assert response.status_code == 200

        blocked = client.post(
            f"/api/v1/workflows/{case_id}/execute-simulation",
            headers={"Idempotency-Key": "not-confirmed"},
            json={
                "user_confirmation": True,
                "confirmation_timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert blocked.status_code == 409

        confirmed = client.post(
            f"/api/v1/workflows/{case_id}/confirm", json={"confirmed": True}
        )
        assert confirmed.status_code == 200
        request = {
            "user_confirmation": True,
            "confirmation_timestamp": datetime.now(timezone.utc).isoformat(),
        }
        headers = {"Idempotency-Key": "confirmed-action-1"}
        first = client.post(
            f"/api/v1/workflows/{case_id}/execute-simulation",
            headers=headers,
            json=request,
        )
        second = client.post(
            f"/api/v1/workflows/{case_id}/execute-simulation",
            headers=headers,
            json=request,
        )
        stale_retry = client.post(
            f"/api/v1/workflows/{case_id}/execute-simulation",
            headers=headers,
            json={
                "user_confirmation": True,
                "confirmation_timestamp": "2000-01-01T00:00:00Z",
            },
        )
        assert first.status_code == 200
        assert second.json()["transaction_id"] == first.json()["transaction_id"]
        assert stale_retry.json()["transaction_id"] == first.json()["transaction_id"]
        assert first.json()["status"] == "SIMULATED"

        pdf = client.get(first.json()["report_url"])
        assert pdf.status_code == 200
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF")


def test_invalid_vehicle_is_rejected_by_validator(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "invalid.sqlite3"))
    with TestClient(app) as client:
        session = client.post("/api/v1/sessions", json={"language": "te"}).json()
        case_id = client.post(
            f"/api/v1/sessions/{session['session_id']}/workflows/breakdown", json={}
        ).json()["case_id"]
        for field, text in {
            "existing_vehicle_number": "NOT-A-PLATE",
            "replacement_vehicle_number": "TS08 CD 5678",
            "ewb_number": "123456789012",
            "location": "Hyderabad",
            "breakdown_reason": "engine issue",
            "remaining_distance_km": "20",
        }.items():
            client.post(
                f"/api/v1/sessions/{session['session_id']}/messages",
                json={"text": text, "language": "te", "field": field, "case_id": case_id},
            )
        result = client.post(f"/api/v1/workflows/{case_id}/validate").json()
        assert result["valid"] is False
        assert any("invalid registration" in error for error in result["errors"])
