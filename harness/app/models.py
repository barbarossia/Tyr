import unicodedata
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

Species = Literal["cat", "dog", "bird", "fish", "small-pet"]
Category = Literal["toy", "food", "bed", "litter", "grooming", "travel"]
PreferenceKey = Literal["preferredSpecies", "preferredCategory", "preferredBudgetCents"]


class Model(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class VisitorRequest(Model):
    visitor_id: UUID


class TurnRequest(VisitorRequest):
    request_id: UUID
    turn_id: UUID
    expected_revision: int = Field(ge=0)
    message: str = Field(min_length=1, max_length=500)

    @field_validator("message")
    @classmethod
    def clean_message(cls, value):
        value = value.strip()
        if not value or any(unicodedata.category(c).startswith("C") for c in value):
            raise ValueError("Message must contain text without control characters")
        return value


class PreferenceRequest(VisitorRequest):
    value: str | int


def validate_preference(key: str, value: str | int) -> str | int:
    if key == "preferredSpecies":
        return Constraints(species=value).species
    if key == "preferredCategory":
        return Constraints(category=value).category
    if key == "preferredBudgetCents" and type(value) is int and 100 <= value <= 50000:
        return value
    raise ValueError("Unsupported preference or invalid value")


class Constraints(Model):
    species: Species | None = None
    category: Category | None = None
    budget_max_cents: int | None = Field(default=None, ge=100, le=50000)
    budget_inclusive: bool = False
    kind: Literal["product", "service"] = "product"
    species_from_preference: bool = False
    category_from_preference: bool = False
    budget_from_preference: bool = False


class Extraction(Model):
    species: Species | None = None
    category: Category | None = None
    budget_max_cents: int | None = Field(default=None, ge=100, le=50000)
    budget_inclusive: bool | None = None
    kind: Literal["product", "service"] | None = None
    policy_topic: Literal["returns", "shipping", "food", "grooming", "unsupported"] | None = None
    save_preference: bool = False
    greeting: bool = False


class Generation(Model):
    answer: str = Field(min_length=1, max_length=1500)
    citations: list[str] = Field(max_length=8)


class SkillInput(Model):
    name: str
    question: str


class Step(Model):
    id: str
    kind: Literal["derive", "validate", "tool", "model", "terminal"]
    action: str


class Skill(Model):
    id: str
    version: str
    name: str
    description: str
    inputs: list[SkillInput]
    tools: list[str]
    steps: list[Step]

    @model_validator(mode="after")
    def validate_steps(self):
        if len({s.id for s in self.steps}) != len(self.steps):
            raise ValueError("Duplicate step ID")
        if not self.steps or self.steps[-1].kind != "terminal":
            raise ValueError("Workflow must end in a terminal step")
        if any(s.kind == "terminal" for s in self.steps[:-1]):
            raise ValueError("Terminal step must be last")
        for step in self.steps:
            if step.kind == "tool" and step.action not in self.tools:
                raise ValueError(f"Tool not permitted: {step.action}")
        return self
