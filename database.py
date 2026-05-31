"""Database setup and models."""
from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import (
    Column, Integer, String, DateTime, Enum, ForeignKey, Text, create_engine
)
from sqlalchemy.orm import DeclarativeBase, relationship, Session


DATABASE_URL = "sqlite:///./events.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


class Base(DeclarativeBase):
    pass


class PreferenceType(str, PyEnum):
    cinema = "cinema"
    theatre = "theatre"
    football = "football"
    concert = "concert"
    museum = "museum"
    sports = "sports"
    comedy = "comedy"
    other = "other"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    town = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    preferences = relationship("UserPreference", back_populates="user", cascade="all, delete-orphan")


class UserPreference(Base):
    __tablename__ = "user_preferences"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    preference = Column(Enum(PreferenceType), nullable=False)

    user = relationship("User", back_populates="preferences")


class CachedEvent(Base):
    """Events fetched from Ticketmaster, cached to avoid repeated API calls."""
    __tablename__ = "cached_events"

    id = Column(Integer, primary_key=True, index=True)
    tm_id = Column(String(100), unique=True, nullable=False)   # Ticketmaster event ID
    title = Column(String(300), nullable=False)
    town = Column(String(100), nullable=False)
    category = Column(Enum(PreferenceType), nullable=False)
    description = Column(Text, nullable=True)
    event_date = Column(String(20), nullable=False)            # ISO date string
    venue = Column(String(300), nullable=True)
    url = Column(String(500), nullable=True)
    cached_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))     # for cache invalidation


def get_db():
    db = Session(engine)
    try:
        yield db
    finally:
        db.close()


def init_db():
    Base.metadata.create_all(bind=engine)