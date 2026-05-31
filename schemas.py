"""Pydantic schemas for request/response validation."""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
from database import PreferenceType


# User schemas 

class UserCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, examples=["Alice"])
    town: str = Field(..., min_length=1, max_length=100, examples=["Berlin"])
    preferences: list[PreferenceType] = Field(
        ..., min_length=1, examples=[["cinema", "theatre"]]
    )


class UserUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    town: Optional[str] = Field(None, min_length=1, max_length=100)
    preferences: Optional[list[PreferenceType]] = None


class UserOut(BaseModel):
    id: int
    name: str
    town: str
    preferences: list[PreferenceType]
    created_at: datetime

    model_config = {"from_attributes": True}


# Event schemas 

class EventOut(BaseModel):
    id: int
    tm_id: str
    title: str
    town: str
    category: PreferenceType
    description: Optional[str]
    event_date: str
    venue: Optional[str]
    url: Optional[str]
    cached_at: datetime

    model_config = {"from_attributes": True}


# Recommendations 
class RecommendationOut(BaseModel):
    user: UserOut
    events: list[EventOut]
    source: str   # "cache" or "ticketmaster"
    message: str
