from contextvars import ContextVar
from contextlib import contextmanager
from collections.abc import Iterator


correlation_id_var: ContextVar[str | None] = ContextVar(
    "correlation_id",
    default=None
)

agent_var: ContextVar[str | None] = ContextVar(
    "agent",
    default=None
)

event_type_var: ContextVar[str | None] = ContextVar(
    "event_type",
    default=None
)


@contextmanager
def logging_context(
    correlation_id: str | None = None,
    agent: str | None = None,
    event_type: str | None = None
) -> Iterator[None]:

    correlation_token = correlation_id_var.set(correlation_id)
    agent_token = agent_var.set(agent)
    event_token = event_type_var.set(event_type)

    try:
        yield

    finally:
        event_type_var.reset(event_token)
        agent_var.reset(agent_token)
        correlation_id_var.reset(correlation_token)


def get_logging_context() -> dict[str, str | None]:

    return {
        "correlation_id": correlation_id_var.get(),
        "agent": agent_var.get(),
        "event_type": event_type_var.get()
    }
