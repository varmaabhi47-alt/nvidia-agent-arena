"""Typed, role-scoped contracts for provider output and transfer assessments."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, create_model

LIMITATION_PREFIXES = ("INSUFFICIENT_EVIDENCE:", "NOT_APPLICABLE:")

def _limitation(value):
    return isinstance(value, str) and value.startswith(LIMITATION_PREFIXES) and len(value) >= 20

def _valid_text(value, minimum=8):
    return isinstance(value, str) and (len(value.strip()) >= minimum or _limitation(value.strip()))

def _valid_list(values):
    return isinstance(values, list) and bool(values) and all(
        (isinstance(item, str) and (len(item.strip()) >= 3 or _limitation(item.strip())))
        for item in values
    )

class AssessmentBase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gap_id: str = Field(min_length=1, max_length=32)
    method_reference: str = Field(min_length=1, max_length=32)
    confidence: Literal["low", "medium", "high", "unknown"]

class MechanismContribution(AssessmentBase):
    mechanism: str = Field(min_length=8, max_length=1200)
    assumptions: list[str] = Field(min_length=1, max_length=8)
    target_domain_constraints: list[str] = Field(min_length=1, max_length=8)
    predicted_effect: str = Field(min_length=8, max_length=500)

    @field_validator("mechanism", "predicted_effect")
    @classmethod
    def explicit_unknown_text(cls, value):
        if not _valid_text(value):
            raise ValueError("use a substantive value or explicit INSUFFICIENT_EVIDENCE:/NOT_APPLICABLE: reason")
        return value

    @field_validator("assumptions", "target_domain_constraints")
    @classmethod
    def explicit_unknown_lists(cls, value):
        if not _valid_list(value):
            raise ValueError("list must contain substantive entries or an explicit limitation reason")
        return value

class FirstPrinciplesContribution(AssessmentBase):
    variables: list[str] = Field(min_length=1, max_length=8)
    governing_equations: list[str] = Field(min_length=1, max_length=6)
    derivation_steps: list[str] = Field(min_length=1, max_length=8)
    dimensional_consistency: str = Field(min_length=8, max_length=500)
    boundary_conditions: list[str] = Field(min_length=1, max_length=8)

    @field_validator("variables", "governing_equations", "derivation_steps", "boundary_conditions")
    @classmethod
    def explicit_unknown_lists(cls, value):
        if not _valid_list(value):
            raise ValueError("list must contain substantive entries or an explicit limitation reason")
        return value

    @field_validator("dimensional_consistency")
    @classmethod
    def explicit_unknown_text(cls, value):
        if not _valid_text(value):
            raise ValueError("use a substantive value or explicit limitation reason")
        return value

class VerificationContribution(AssessmentBase):
    falsification_test: str = Field(min_length=8, max_length=700)
    failure_criteria: str = Field(min_length=8, max_length=500)
    prior_art_status: str = Field(min_length=8, max_length=300)
    evidence_refs: list[str] = Field(min_length=1, max_length=8)

    @field_validator("falsification_test", "failure_criteria", "prior_art_status")
    @classmethod
    def explicit_unknown_text(cls, value):
        if not _valid_text(value):
            raise ValueError("use a substantive value or explicit limitation reason")
        return value

    @field_validator("evidence_refs")
    @classmethod
    def references_must_be_exact_or_explicitly_limited(cls, values):
        if len(values) == 1 and _limitation(values[0]):
            return values
        if len(set(values)) != len(values) or any(
            not (value.startswith("R") and value[1:].isdigit()) for value in values
        ):
            raise ValueError("evidence_refs must be unique exact R-number IDs or one explicit INSUFFICIENT_EVIDENCE reason")
        if len(values) < 2:
            raise ValueError("provide at least two source references or an explicit evidence limitation")
        return values

ROLE_ASSESSMENT_MODELS = {
    "mechanism_engineer": MechanismContribution,
    "first_principles_engineer": FirstPrinciplesContribution,
    "verification_engineer": VerificationContribution,
}
ROLE_FIELDS = {
    "mechanism_engineer": {"mechanism", "assumptions", "target_domain_constraints", "predicted_effect"},
    "first_principles_engineer": {"variables", "governing_equations", "derivation_steps", "dimensional_consistency", "boundary_conditions"},
    "verification_engineer": {"falsification_test", "failure_criteria", "prior_art_status", "evidence_refs"},
}
ALL_ASSESSORS = frozenset(ROLE_ASSESSMENT_MODELS)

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
        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError("recipients must be non-empty strings")
        return values

def agent_message_model_for_role(role):
    """Build the provider-facing JSON schema with the exact assessment model for this role."""
    assessment_type = ROLE_ASSESSMENT_MODELS.get(role, dict)
    return create_model(
        "AgentMessage_" + role,
        __base__=AgentMessage,
        to=(list[str], ...),
        tool_calls=(list[dict], ...),
        tasks=(list[dict], ...),
        code_patch=(str, ...),
        transfer_assessments=(list[assessment_type], ...),
    )

def validate_agent_message(value, role=None):
    """Validate envelope and role schema; preserve valid per-candidate contributions."""
    try:
        schema = ROLE_ASSESSMENT_MODELS.get(role)
        if not isinstance(value, dict):
            raise ValueError("expected a JSON object")
        if value.get("transfer_assessments") and schema is None:
            raise ValueError(f"{role or 'this role'} is not authorized to submit transfer assessments")
        envelope = dict(value)
        raw_assessments = envelope.pop("transfer_assessments", [])
        if not isinstance(raw_assessments, list) or len(raw_assessments) > 5:
            raise ValueError("transfer_assessments must be a list with at most five items")
        parsed = AgentMessage.model_validate({**envelope, "transfer_assessments": []})
        accepted, errors = [], []
        for index, item in enumerate(raw_assessments or []):
            try:
                if schema is None:
                    raise ValueError(f"{role or 'this role'} is not authorized to submit transfer assessments")
                accepted.append(schema.model_validate(item).model_dump())
            except (ValidationError, ValueError) as exc:
                details = exc.errors() if isinstance(exc, ValidationError) else [{"loc": (), "msg": str(exc)}]
                errors.extend({
                    "field": "transfer_assessments.%d.%s" % (
                        index, ".".join(str(part) for part in detail["loc"])
                    ),
                    "error": str(detail["msg"])[:180],
                } for detail in details[:8])
        result = parsed.model_dump()
        result["transfer_assessments"] = accepted
        return result, errors or None
    except (ValidationError, ValueError) as exc:
        details = exc.errors() if isinstance(exc, ValidationError) else [{"loc": (), "msg": str(exc)}]
        return None, [
            {"field": ".".join(str(part) for part in item["loc"]), "error": str(item["msg"])[:180]}
            for item in details[:12]
        ]

ASSESSMENT_REQUIRED_FIELDS = (
    "mechanism", "assumptions", "variables", "governing_equations", "derivation_steps",
    "dimensional_consistency", "boundary_conditions", "target_domain_constraints",
    "predicted_effect", "falsification_test", "failure_criteria", "prior_art_status",
    "evidence_refs", "confidence",
)

def _field_present(value, field=None):
    if field == "evidence_refs":
        return isinstance(value, list) and bool(value) and (
            (len(value) == 1 and _limitation(value[0])) or
            (len(value) >= 2 and len(set(value)) == len(value) and
             all(isinstance(item, str) and item.startswith("R") and item[1:].isdigit() for item in value))
        )
    if isinstance(value, str):
        return bool(value.strip()) and (len(value.strip()) >= 3 or _limitation(value.strip()))
    return _valid_list(value)

def merge_assessment_contributions(conversation):
    """Merge independent contributions; a candidate is complete only with all three assessors."""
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
                if field not in {"gap_id", "method_reference"} and value not in (None, "", []):
                    item[field] = value
            if role not in item["contributors"]:
                item["contributors"].append(role)
    result = []
    for item in merged.values():
        missing_fields = [field for field in ASSESSMENT_REQUIRED_FIELDS if not _field_present(item.get(field), field)]
        missing_roles = sorted(ALL_ASSESSORS - set(item["contributors"]))
        limitations = [
            field for field in ASSESSMENT_REQUIRED_FIELDS
            if _limitation(item.get(field)) or (
                isinstance(item.get(field), list) and any(_limitation(v) for v in item[field])
            )
        ]
        item["missing_fields"] = missing_fields
        item["missing_roles"] = missing_roles
        item["complete"] = not missing_fields and not missing_roles
        item["assessment_state"] = (
            "insufficient_evidence" if item["complete"] and limitations
            else "complete_unvalidated" if item["complete"] else "incomplete"
        )
        item["limitation_fields"] = limitations
        result.append(item)
    return result
