"""Typed protocol contracts ready for a PydanticAI output adapter.

The NVIDIA client remains the live inference path until structured-output
compatibility is explicitly verified against the configured NVIDIA model.
"""
from pydantic import BaseModel, ConfigDict, Field, field_validator

class ToolRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    arguments: dict = Field(default_factory=dict)

class TaskProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=160)
    owner: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=700)
    acceptance_criteria: str = Field(min_length=1, max_length=400)
    priority: str = "normal"

    @field_validator("priority")
    @classmethod
    def valid_priority(cls, value: str) -> str:
        return value if value in {"high", "normal", "low"} else "normal"

class AgentTurn(BaseModel):
    """Structured specialist response contract."""
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=12000)
    to: list[str] = Field(default_factory=list, max_length=13)
    tool_calls: list[ToolRequest] = Field(default_factory=list, max_length=2)
    tasks: list[TaskProposal] = Field(default_factory=list, max_length=2)
    code_patch: str = Field(default="", max_length=40000)

    @field_validator("message")
    @classmethod
    def nonblank_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Agent contribution must not be blank.")
        return value.strip()
