"""Pydantic response models for the usage dashboard API."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class UsageRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: date
    service: str
    region: str
    requests: int
    errors: int
    p95_ms: float | None
    cost_usd: float | None


class DataNote(BaseModel):
    date: str | None
    service: str | None
    field: str
    problem: str
    action: str


class MetricValue(BaseModel):
    value: float | None
    change_pct: float | None


class ServiceSummary(BaseModel):
    service: str
    errors_per_request: MetricValue
    p95_ms: MetricValue
    cost_per_1k_requests: MetricValue


class Period(BaseModel):
    from_date: str | None = Field(default=None, alias="from")
    to_date: str | None = Field(default=None, alias="to")
    model_config = ConfigDict(populate_by_name=True)


class SummaryResponse(BaseModel):
    as_of: str | None
    period: Period
    comparison_period: Period
    services: list[ServiceSummary]


class UsageResponse(BaseModel):
    records: list[UsageRecord]


class ServicesResponse(BaseModel):
    services: list[str]


class NotesResponse(BaseModel):
    notes: list[DataNote]
