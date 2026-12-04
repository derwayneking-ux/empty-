"""Provider-neutral LLM types. Engine code only ever sees these."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str = ""


@dataclass
class Message:
    role: str  # system | user | assistant | tool
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None
    images: list[str] = field(default_factory=list)  # data: URLs, user messages only

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "content": self.content,
            "tool_calls": [tc.__dict__ for tc in self.tool_calls],
            "tool_call_id": self.tool_call_id,
            "name": self.name,
            "images": list(self.images),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Message":
        return cls(
            role=d["role"],
            content=d.get("content") or "",
            tool_calls=[ToolCall(**tc) for tc in d.get("tool_calls") or []],
            tool_call_id=d.get("tool_call_id"),
            name=d.get("name"),
            images=list(d.get("images") or []),
        )


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall]
    model: str
    provider: str
    usage: dict[str, Any] = field(default_factory=dict)


class ProviderError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, retryable: bool = False, retry_after: float | None = None,
                 kind: str | None = None):
        from .failures import classify  # local import: failures has no dependencies, base must stay import-light

        super().__init__(message)
        self.status = status
        self.retryable = retryable
        f = classify(status, message, retry_after)
        self.kind = kind or f.kind  # too_large | rate_minute | quota_day | auth | model_missing | outage | network | bad_request
        self.retry_after = retry_after if retry_after is not None else f.retry_after  # seconds until it should work again
        self.limit = f.limit  # the token limit the provider quoted, when it did
        self.requested = f.requested


class LLMProvider(Protocol):
    name: str

    async def complete(
        self,
        messages: list[Message],
        *,
        model: str,
        tools: list[ToolSpec] | None = None,
        temperature: float = 0.3,
        json_mode: bool = False,
    ) -> LLMResponse: ...
