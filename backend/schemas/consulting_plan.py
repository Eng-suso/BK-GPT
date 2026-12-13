"""Only structured signals from the customer may enter the private work plan."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PlanItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=300)
    role: str = Field(default="", max_length=100)
    due: date | None = None
    status: Literal["todo", "doing", "blocked", "done"] = "todo"
    note: str = Field(default="", max_length=600)


class ConsultingPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(default=0, ge=0)
    discovery: list[PlanItem] = Field(default_factory=list, max_length=100)
    actions: list[PlanItem] = Field(default_factory=list, max_length=100)
    baseline: int | None = Field(default=None, gt=0)
    alternative: int | None = Field(default=None, gt=0)
    volume: int | None = Field(default=None, gt=0, le=1_000_000_000)
    investment: float | None = Field(default=None, ge=0, le=1e12)
    recurring: float | None = Field(default=None, ge=0, le=1e12)
    feedback_enabled: bool = False


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: Literal["aligned", "steps", "time", "cost", "meeting"]


class ClientReply(Feedback):
    id: str
    received: str
    scenario: str | None
    version: int | None


class ConsultingRecord(BaseModel):
    plan: ConsultingPlan
    replies: list[ClientReply]
