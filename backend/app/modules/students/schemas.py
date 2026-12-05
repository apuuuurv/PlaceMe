"""Pydantic schemas for tenant-scoped student profiles."""

import uuid

from pydantic import BaseModel, Field


class StudentProfileCreate(BaseModel):
    user_id: uuid.UUID
    roll_number: str = Field(min_length=2, max_length=64)
    department: str = Field(min_length=2, max_length=100)
    graduation_year: int = Field(ge=2020, le=2035)


class StudentProfileOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    roll_number: str
    department: str
    graduation_year: int
