"""Typed contracts for agent messages and cross-field transfer assessments.

Adapted from the Instructor/Pydantic validation pattern: validate model output
before it enters orchestration; preserve explicit errors instead of silently
coercing malformed structures.
"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class TransferAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gap_id: str = Field(min_length=1, max_length=32)
    method_reference: str = Field(min_length=1, max_length=32)
    mechanism: str = Field(min_length=12, max_length=1200)
    assumptions: list[str] = Field(min_length=1, max_length=8)
    variables: list[str] = Field(min_length=1, max_length=8)
    governing_equations: list[str] = Field(min_length=1, max_length=6)
    derivation_steps: list[str] = Field(min_length=2, max_length=8)
    dimensional_consistency: str = Field(min_length=12, max_length=500)
    boundary_conditions: list[str] = Field(min_length=1, max_length=8)
    target_domain_constraints: list[str] = Field(min_length=1, max_length=8)
    predicted_effect: str = Field(min_length=8, max_length=500)
    falsification_test: str = Field(min_length=12, max_length=700)
    failure_criteria: str = Field(min_length=8, max_length=500)
    prior_art_status: str = Field(min_length=3, max_length=300)
    evidence_refs: list[str] = Field(min_length=2, max_length=8)
    confidence: Literal["low", "medium", "high", "unknown"]

    @field_validator("evidence_refs")
    @classmethod
    def references_must_be_exact(cls, values):
        if any(not value.startswith("R") or not value[1:].isdigit() for value in values):
            raise ValueError("evidence_refs must contain exact R-number IDs")
        if len(set(values)) != len(values):
            raise ValueError("evidence_refs must not contain duplicates")
        return values


class AgentMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=2400)
    to: list[str] = Field(default_factory=list, max_length=3)
    tool_calls: list[dict] = Field(default_factory=list, max_length=8)
    tasks: list[dict] = Field(default_factory=list, max_length=2)
    code_patch: str = Field(default="", max_length=40000)
    transfer_assessments: list[TransferAssessment] = Field(default_factory=list, max_length=5)

    @field_validator("to")
    @classmethod
    def recipients_must_be_strings(cls, values):
        if any(not value.strip() for value in values):
            raise ValueError("recipients must be non-empty strings")
        return values


def validate_agent_message(value):
    """Return a normalized dict, or a concise actionable validation error."""
    try:
        parsed = AgentMessage.model_validate(value)
        return parsed.model_dump(), None
    except ValidationError as exc:
        issues = [
            {"field": ".".join(str(part) for part in item["loc"]),
             "error": item["msg"][:180]}
            for item in exc.errors()[:12]
        ]
        return None, issues
