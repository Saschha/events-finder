"""CRUD helpers — all DB logic lives here."""
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

import database as db
import schemas

CACHE_TTL_HOURS = 3


# Users 

def create_user(session: Session, payload: schemas.UserCreate) -> db.User:
    user = db.User(name=payload.name, town=payload.town)
    session.add(user)
    session.flush()
    for pref in payload.preferences:
        session.add(db.UserPreference(user_id=user.id, preference=pref))
    session.commit()
    session.refresh(user)
    return user


def get_user(session: Session, user_id: int) -> db.User | None:
    return session.get(db.User, user_id)


def list_users(session: Session) -> list[db.User]:
    return session.query(db.User).all()


def update_user(session: Session, user: db.User, payload: schemas.UserUpdate) -> db.User:
    if payload.name is not None:
        user.name = payload.name
    if payload.town is not None:
        user.town = payload.town
    if payload.preferences is not None:
        for p in user.preferences:
            session.delete(p)
        session.flush()
        for pref in payload.preferences:
            session.add(db.UserPreference(user_id=user.id, preference=pref))
    session.commit()
    session.refresh(user)
    return user


def delete_user(session: Session, user: db.User) -> None:
    session.delete(user)
    session.commit()


#  Event cache 
def _cache_is_fresh(session: Session, town: str, prefs: list) -> bool:
    """True if we have a recent cache entry for this town+pref combo."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=CACHE_TTL_HOURS)
    pref_values = [p.value for p in prefs]
    result = (
        session.query(db.CachedEvent)
        .filter(
            db.CachedEvent.town.ilike(town),
            db.CachedEvent.category.in_(pref_values),
            db.CachedEvent.cached_at >= cutoff,
        )
        .first()
    )
    return result is not None


def upsert_cached_events(session: Session, events: list[dict]) -> None:
    """Insert new events; skip duplicates (same Ticketmaster ID)."""
    for ev in events:
        exists = (
            session.query(db.CachedEvent)
            .filter_by(tm_id=ev["tm_id"])
            .first()
        )
        if exists:
            # Refresh cache timestamp so TTL resets
            exists.cached_at = datetime.now(timezone.utc)
        else:
            session.add(db.CachedEvent(**ev))
    session.commit()


def get_cached_events(session: Session, town: str, prefs: list) -> list[db.CachedEvent]:
    """Return cached events for this town matching the given preferences."""
    pref_values = [p.value for p in prefs]
    return (
        session.query(db.CachedEvent)
        .filter(
            db.CachedEvent.town.ilike(town),
            db.CachedEvent.category.in_(pref_values),
        )
        .order_by(db.CachedEvent.event_date)
        .all()
    )