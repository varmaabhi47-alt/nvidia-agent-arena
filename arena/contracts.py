"""Typed, role-scoped contracts for agent messages and transfer assessments."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

class AssessmentBase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gap_id: str = Field(min_length=1, max_length=32)
    method_reference: str = Field(min_length=1, max_length=32)
    confidence: Literal["low", "medium", "high", "unknown"]

class MechanismContribution(AssessmentBase):
    mechanism: str = Field(min_length=12, max_length=1200)
    assumptions: list[str] = Field(min_length=1, max_length=8)
    target_domain_constraints: list[str] = Field(min_length=1, max_length=8)
    predicted_effect: str = Field(min_length=8, max_length=500)

class FirstPrinciplesContribution(AssessmentBase):
    variables: list[str] = Field(min_length=1, max_length=8)
    governing_equations: list[str] = Field(min_length=1, max_length=6)
    derivation_steps: list[str] = Field(min_length=2, max_length=8)
    dimensional_consistency: str = Field(min_length=12, max_length=500)
    boundary_conditions: list[str] = Field(min_length=1, max_length=8)

class VerificationContribution(AssessmentBase):
    falsification_test: str = Field(min_length=12, max_length=700)
    failure_criteria: str = Field(min_length=8, max_length=500)
    prior_art_status: str = Field(min_length=3, max_length=300)
    evidence_refs: list[str] = Field(min_length=2, max_length=8)

    @field_validator("evidence_refs")
    @classmethod
    def references_must_be_exact(cls, values):
        if any(not value.startswith("R") or not value[1:].isdigit() for value in values):
            raise ValueError("evidence_refs must contain exact R-number IDs")
        if len(set(values)) != len(values):
            raise ValueError("evidence_refs must not contain duplicates")
        return values

ROLE_ASSESSMENT_MODELS = {
    "mechanism_engineer": MechanismContribution,
    "first_principles_engineer": FirstPrinciplesContribution,
    "verification_engineer": VerificationContribution,
}

class AgentMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=2400)
    to: list[str] = Field(default_factory=list, max_length=3)
    tool_calls: list[dict] = Field(default_factory=list, max_length=8)
    tasks: list[dict] = Field(default_factory=list, max_length=2)
    code_patch: str = Field(default="", max_length=40000)
    transfer_assessments: list[dict] = Field(default_factory=list, max_length=5)

    @field_validator("to")
    @classmethod
    def recipients_must_be_strings(cls, values):
        if any(not value.strip() for value in values):
            raise ValueError("recipients must be non-empty strings")
        return values

def validate_agent_message(value, role=None):
    """Validate the envelope and role-specific assessment contributions."""
    try:
        parsed = AgentMessage.model_validate(value)
        if parsed.transfer_assessments:
            schema = ROLE_ASSESSMENT_MODELS.get(role)
            if schema is None:
                raise ValueError(f"{role or 'this role'} is not authorized to submit transfer assessments")
            parsed.transfer_assessments = [
                schema.model_validate(item).model_dump() for item in parsed.transfer_assessments
            ]
        return parsed.model_dump(), None
    except (ValidationError, ValueError) as exc:
        errors = exc.errors() if isinstance(exc, ValidationError) else [{"loc": ("transfer_assessments",), "msg": str(exc)}]
        return None, [
            {"field": ".".join(str(part) for part in item["loc"]), "error": str(item["msg"])[:180]}
            for item in errors[:12]
        ]


ASSESSMENT_REQUIRED_FIELDS = (
    "mechanism", "assumptions", "variables", "governing_equations", "derivation_steps",
    "dimensional_consistency", "boundary_conditions", "target_domain_constraints",
    "predicted_effect", "falsification_test", "failure_criteria", "prior_art_status",
    "evidence_refs", "confidence",
)

def merge_assessment_contributions(conversation):
    """Deterministically combine role-scoped contributions by candidate identity."""
    merged = {}
    for message in conversation:
        role = message.get("from")
        if role not in ROLE_ASSESSMENT_MODELS or message.get("status") not in (None, "ok"):
            continue
        for contribution in message.get("transfer_assessments", []):
            if not isinstance(contribution, dict):
                continue
            key = (contribution.get("gap_id"), contribution.get("method_reference"))
            if not all(key):
                continue
            item = merged.setdefault(key, {"gap_id": key[0], "method_reference": key[1], "contributors": []})
            for field, value in contribution.items():
                if field not in {"gap_id", "method_reference", "confidence"} and value not in (None, "", []):
                    item.setdefault(field, value)
            item["contributors"].append(role)
            confidence = contribution.get("confidence", "unknown")
            if confidence == "unknown" or item.get("confidence") in (None, "unknown"):
                item["confidence"] = confidence
    result = []
    for item in merged.values():
        missing = []
        for field in ASSESSMENT_REQUIRED_FIELDS:
            value = item.get(field)
            if field == "evidence_refs":
                valid = isinstance(value, list) and bool(value)
            elif field in {"assumptions", "variables", "governing_equations", "derivation_steps",
                           "boundary_conditions", "target_domain_constraints"}:
                valid = isinstance(value, list) and bool(value)
            else:
                valid = isinstance(value, str) and bool(value.strip())
            if not valid:
                missing.append(field)
        item["missing_fields"] = missing
        item["complete"] = not missing
        result.append(item)
    return result
