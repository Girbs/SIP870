from typing import Any, Literal
from pydantic import BaseModel, Field


class ValidationIssue(BaseModel):
    field: str
    code: str
    message: str
    severity: Literal["error", "warning"] = "error"
    source: Literal["deterministic", "ai", "system"]
    extracted_value: Any = None
    expected_value: Any = None


class ValidationReport(BaseModel):
    status: Literal["passed", "failed"]
    issues: list[ValidationIssue] = Field(default_factory=list)
    correction_attempt: int = Field(default=0, ge=0)
