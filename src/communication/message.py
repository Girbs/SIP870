from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class AgentMessage(BaseModel):

    event_id: UUID = Field(default_factory=uuid4)
    correlation_id: UUID
    event_type: str
    sender: str

    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    schema_version: str = "1.0"
    payload: dict[str, Any] = Field(default_factory=dict)