# Local Events Finder

Register your name, town, and preferences (cinema, concert, football…). The app fetches **real events** from the Ticketmaster Discovery API and caches them locally for 3 hours so repeated calls are fast and don't consume API quota.

## Stack

FastAPI 
SQLAlchemy 2 
SQLite 
Pydantic v2 
Ticketmaster Discovery API 
uv 

## Project layout

local_events_app/
─ main.py            
─ database.py        
─ schemas.py         
─ crud.py           
─ ticketmaster.py    
─ test_app.py
─ pyproject.toml
─ postman_collection.json
─ README.md


## Setup


1. Create a `.env` file:

```env
TICKETMASTER_API_KEY=YOUR_API_KEY_HERE

### 1. Get a free Ticketmaster API key

Sign up at https://developer.ticketmaster.com.

### 2. Install & run

```bash
uv sync              

uv run uvicorn main:app --reload   
uv run pytest                      
```

Open http://localhost:8000/docs for the interactive Swagger UI.

## API overview

### Users — store who you are and what you like

 Method      Path             Description 

 `POST`      `/users`         Register with name, town, preferences 
 `GET`       `/users`         List all users 
 `GET`       `/users/{id}`    Get a user 
 `PATCH`     `/users/{id}`    Update name / town / preferences 
 `DELETE`    `/users/{id}`    Remove a user 

### Recommendations — the core feature

 Method    Path                                        Description 

 `GET`     `/users/{id}/recommendations`               Real events for your town + preferences, next 3 days 
 `GET`     `/users/{id}/recommendations?refresh=true`  Force a fresh fetch from Ticketmaster 

### Cache — inspect or reset the local event store

 Method    Path       Description 

 `GET`     `/cache`   All events currently cached 
 `DELETE`  `/cache`   Wipe the cache 

### Meta

 Method    Path 

 `GET`     `/categories` 

## How caching works


GET /users/{id}/recommendations
 Cache fresh? (< 3 h) ──► return from DB  [source: "cache"]
 Cache stale / empty  ──► call Ticketmaster
                                   upsert results into DB
                                   return events        [source: "ticketmaster"]


Cache TTL is `CACHE_TTL_HOURS = 3` in `crud.py`.  
Use `?refresh=true` to bypass it, or `DELETE /cache` to wipe everything.

## Supported categories

`cinema` · `theatre` · `football` · `concert` · `museum` · `sports` · `comedy` · `other`


## Run tests

```bash
uv run pytest
```

Tests mock the Ticketmaster client so no API key is needed to run them.

