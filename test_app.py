"""Tests — unit + integration."""
import pytest
from datetime import datetime, timedelta
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import database
_TEST_URL = "sqlite:///:memory:"
database.DATABASE_URL = _TEST_URL
database.engine = create_engine(_TEST_URL, connect_args={"check_same_thread": False})

from database import Base, get_db, PreferenceType, CachedEvent
from main import app
import crud
import schemas

# Sample Ticketmaster-shaped data 

def _fake_tm_events(town="Berlin", category=PreferenceType.concert):
    return [
        {
            "tm_id": "TM-001",
            "title": "Rock Night",
            "town": town,
            "category": category,
            "description": None,
            "event_date": str(datetime.utcnow().date()),
            "venue": "Arena Berlin",
            "url": "https://ticketmaster.de/event/TM-001",
        }
    ]


# Fixtures 

@pytest.fixture
def db_session():
    engine = create_engine(_TEST_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    session = Session(engine)
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    engine = create_engine(_TEST_URL, connect_args={"check_same_thread": False})
    conn = engine.connect()
    Base.metadata.create_all(bind=conn)

    def override_get_db():
        s = Session(bind=conn)
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_get_db

    import main as main_mod
    _real = main_mod.init_db
    main_mod.init_db = lambda: None

    with TestClient(app, raise_server_exceptions=True) as c:
        yield c

    main_mod.init_db = _real
    app.dependency_overrides.clear()
    conn.close()


# Unit tests 

class TestCrudUser:
    def test_create_user(self, db_session):
        user = crud.create_user(
            db_session,
            schemas.UserCreate(name="Alice", town="Berlin", preferences=[PreferenceType.cinema]),
        )
        assert user.id is not None
        assert user.name == "Alice"
        assert len(user.preferences) == 1

    def test_update_preferences(self, db_session):
        user = crud.create_user(
            db_session,
            schemas.UserCreate(name="Bob", town="Munich", preferences=[PreferenceType.football]),
        )
        updated = crud.update_user(
            db_session, user,
            schemas.UserUpdate(preferences=[PreferenceType.theatre, PreferenceType.concert]),
        )
        assert {p.preference for p in updated.preferences} == {
            PreferenceType.theatre, PreferenceType.concert
        }


class TestEventCache:
    def test_upsert_and_retrieve(self, db_session):
        events = _fake_tm_events("Berlin", PreferenceType.concert)
        crud.upsert_cached_events(db_session, events)
        cached = crud.get_cached_events(db_session, "Berlin", [PreferenceType.concert])
        assert len(cached) == 1
        assert cached[0].title == "Rock Night"

    def test_upsert_deduplicates(self, db_session):
        events = _fake_tm_events("Berlin", PreferenceType.concert)
        crud.upsert_cached_events(db_session, events)
        crud.upsert_cached_events(db_session, events)   # same TM id
        cached = crud.get_cached_events(db_session, "Berlin", [PreferenceType.concert])
        assert len(cached) == 1

    def test_cache_freshness(self, db_session):
        events = _fake_tm_events("Berlin", PreferenceType.concert)
        crud.upsert_cached_events(db_session, events)
        assert crud._cache_is_fresh(db_session, "Berlin", [PreferenceType.concert]) is True

    def test_stale_cache(self, db_session):
        events = _fake_tm_events("Berlin", PreferenceType.concert)
        crud.upsert_cached_events(db_session, events)
        # manually backdate cached_at
        row = db_session.query(CachedEvent).first()
        row.cached_at = datetime.utcnow() - timedelta(hours=4)
        db_session.commit()
        assert crud._cache_is_fresh(db_session, "Berlin", [PreferenceType.concert]) is False


# Integration tests 

class TestUserAPI:
    def test_create_user(self, client):
        resp = client.post("/users", json={
            "name": "Eve", "town": "Frankfurt", "preferences": ["cinema", "concert"]
        })
        assert resp.status_code == 201
        assert set(resp.json()["preferences"]) == {"cinema", "concert"}

    def test_get_nonexistent(self, client):
        assert client.get("/users/9999").status_code == 404

    def test_update_user(self, client):
        uid = client.post("/users", json={
            "name": "Frank", "town": "Dresden", "preferences": ["football"]
        }).json()["id"]
        resp = client.patch(f"/users/{uid}", json={"town": "Leipzig"})
        assert resp.json()["town"] == "Leipzig"

    def test_delete_user(self, client):
        uid = client.post("/users", json={
            "name": "Grace", "town": "Bonn", "preferences": ["museum"]
        }).json()["id"]
        assert client.delete(f"/users/{uid}").status_code == 204
        assert client.get(f"/users/{uid}").status_code == 404


class TestRecommendationsAPI:
    def test_recommendations_calls_ticketmaster_on_cold_cache(self, client):
        uid = client.post("/users", json={
            "name": "Heidi", "town": "Berlin", "preferences": ["concert"]
        }).json()["id"]

        with patch("ticketmaster.fetch_events", return_value=_fake_tm_events()) as mock_tm:
            resp = client.get(f"/users/{uid}/recommendations")

        assert resp.status_code == 200
        body = resp.json()
        assert body["source"] == "ticketmaster"
        assert len(body["events"]) == 1
        assert body["events"][0]["title"] == "Rock Night"
        mock_tm.assert_called_once()

    def test_recommendations_uses_cache_on_warm_cache(self, client):
        uid = client.post("/users", json={
            "name": "Ivan", "town": "Berlin", "preferences": ["concert"]
        }).json()["id"]

        # prime the cache via first call
        with patch("ticketmaster.fetch_events", return_value=_fake_tm_events()):
            client.get(f"/users/{uid}/recommendations")

        # second call — TM should NOT be called
        with patch("ticketmaster.fetch_events") as mock_tm:
            resp = client.get(f"/users/{uid}/recommendations")

        assert resp.json()["source"] == "cache"
        mock_tm.assert_not_called()

    def test_refresh_param_bypasses_cache(self, client):
        uid = client.post("/users", json={
            "name": "Julia", "town": "Berlin", "preferences": ["concert"]
        }).json()["id"]

        with patch("ticketmaster.fetch_events", return_value=_fake_tm_events()):
            client.get(f"/users/{uid}/recommendations")

        with patch("ticketmaster.fetch_events", return_value=_fake_tm_events()) as mock_tm:
            resp = client.get(f"/users/{uid}/recommendations?refresh=true")

        assert resp.json()["source"] == "ticketmaster"
        mock_tm.assert_called_once()