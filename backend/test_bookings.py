import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import create_engine

import main


@pytest.fixture
def client(monkeypatch):
    # Every test gets a fresh, empty in-memory database.
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    monkeypatch.setattr(main, "engine", test_engine)
    with TestClient(main.app) as c:
        yield c


BOOKING = {
    "court": 1,
    "day": "2026-12-01",
    "start_hour": 18,
    "player_name": "Asha",
    "phone": "9999999999",
}


def test_create_booking_is_pending(client):
    r = client.post("/bookings", json=BOOKING)
    assert r.status_code == 201
    assert r.json()["status"] == "pending"


# TYPE THIS ONE YOURSELF
def test_double_booking_is_blocked(client):
    assert client.post("/bookings", json=BOOKING).status_code == 201
    assert client.post("/bookings", json=BOOKING).status_code == 409


def test_rejected_slot_can_be_booked_again(client):
    first = client.post("/bookings", json=BOOKING).json()
    client.post(f"/bookings/{first['id']}/reject")
    assert client.post("/bookings", json=BOOKING).status_code == 201


def test_outside_opening_hours_is_refused(client):
    r = client.post("/bookings", json={**BOOKING, "start_hour": 3})
    assert r.status_code == 400


def test_slots_show_pending_status(client):
    client.post("/bookings", json=BOOKING)
    slots = client.get("/slots", params={"day": "2026-12-01"}).json()
    slot = next(s for s in slots if s["court"] == 1 and s["start"] == "18:00")
    assert slot["status"] == "pending"
