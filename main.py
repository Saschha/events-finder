"""Local Events Finder — main application."""
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session

import crud
import schemas
import ticketmaster
from database import get_db, init_db, PreferenceType

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s  %(name)s  %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Local Events Finder",
    description=(
        "Register with your town and preferences. "
        "We fetch real events from Ticketmaster and cache them locally."
    ),
    version="2.0.0",
    lifespan=lifespan,
)


# Users 
@app.post("/users", response_model=schemas.UserOut, status_code=status.HTTP_201_CREATED, tags=["Users"])
def create_user(payload: schemas.UserCreate, db: Session = Depends(get_db)):
    """Register a new user with their town and event preferences."""
    return _user_out(crud.create_user(db, payload))


@app.get("/users", response_model=list[schemas.UserOut], tags=["Users"])
def list_users(db: Session = Depends(get_db)):
    return [_user_out(u) for u in crud.list_users(db)]


@app.get("/users/{user_id}", response_model=schemas.UserOut, tags=["Users"])
def get_user(user_id: int, db: Session = Depends(get_db)):
    user = crud.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return _user_out(user)


@app.patch("/users/{user_id}", response_model=schemas.UserOut, tags=["Users"])
def update_user(user_id: int, payload: schemas.UserUpdate, db: Session = Depends(get_db)):
    user = crud.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return _user_out(crud.update_user(db, user, payload))


@app.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["Users"])
def delete_user(user_id: int, db: Session = Depends(get_db)):
    user = crud.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    crud.delete_user(db, user)


# Recommendations 

@app.get("/users/{user_id}/recommendations", response_model=schemas.RecommendationOut, tags=["Recommendations"])
def get_recommendations(user_id: int, refresh: bool = False, db: Session = Depends(get_db)):
    """
    Get real events from Ticketmaster for the user's town and preferences (next 3 days).

    - Results are cached locally for 3 hours.
    - Pass `?refresh=true` to force a fresh fetch.
    - Requires `TM_API_KEY` environment variable.
    """
    user = crud.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    prefs = [p.preference for p in user.preferences]
    source = "cache"

    cache_hit = crud._cache_is_fresh(db, user.town, prefs)
    if not cache_hit or refresh:
        try:
            raw = ticketmaster.fetch_events(user.town, prefs)
            crud.upsert_cached_events(db, raw)
            source = "ticketmaster"
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        except Exception as exc:
            logging.warning("Ticketmaster unavailable, serving from cache: %s", exc)
            source = "cache (ticketmaster unavailable)"

    events = crud.get_cached_events(db, user.town, prefs)
    pref_labels = [p.value for p in prefs]

    if events:
        msg = f"Found {len(events)} event(s) in {user.town} for: {', '.join(pref_labels)}."
    else:
        msg = (
            f"No events found in {user.town} for {', '.join(pref_labels)} in the next 3 days. "
            f"Try a larger city or different preferences."
        )

    return schemas.RecommendationOut(
        user=_user_out(user),
        events=events,
        source=source,
        message=msg,
    )


# Cache 

@app.get("/cache", response_model=list[schemas.EventOut], tags=["Cache"])
def list_cache(db: Session = Depends(get_db)):
    """Inspect all events currently stored in the local cache."""
    from database import CachedEvent
    return db.query(CachedEvent).order_by(CachedEvent.event_date).all()


@app.delete("/cache", status_code=status.HTTP_204_NO_CONTENT, tags=["Cache"])
def clear_cache(db: Session = Depends(get_db)):
    """Wipe the event cache so the next recommendation re-fetches from Ticketmaster."""
    from database import CachedEvent
    db.query(CachedEvent).delete()
    db.commit()


# Debug — see raw TM response 

@app.get("/debug/ticketmaster", tags=["Debug"])
def debug_ticketmaster(town: str = "Munich", category: str = "concert"):
    """
    Call Ticketmaster directly and return the raw result.
    Use this to verify your API key and check what events are available.
    Example: /debug/ticketmaster?town=Munich&category=concert
    """
    try:
        pref = PreferenceType(category)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown category '{category}'")
    try:
        events = ticketmaster.fetch_events(town, [pref])
        return {"town": town, "category": category, "count": len(events), "events": events}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


# Meta 
@app.get("/categories", tags=["Meta"])
def list_categories():
    return [e.value for e in PreferenceType]


# Helpers 

def _user_out(user) -> schemas.UserOut:
    return schemas.UserOut(
        id=user.id,
        name=user.name,
        town=user.town,
        preferences=[p.preference for p in user.preferences],
        created_at=user.created_at,
    )