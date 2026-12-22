
from typing import Any, Sequence

from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from qdrant_client import QdrantClient


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Return deterministic 64-number embeddings for offline tests."""

    return DeterministicFakeEmbedding(size=64)


def memory_qdrant() -> QdrantClient:
    """Return an in-memory Qdrant client for offline tests."""

    return QdrantClient(":memory:")


def _schema_summary(schema: Any) -> Any:
    """Return a simple, JSON-friendly view of a tool argument schema."""

    if schema is None:
        return None
    if isinstance(schema, dict):
        return schema
    model_json_schema = getattr(schema, "model_json_schema", None)
    if callable(model_json_schema):
        try:
            return model_json_schema()
        except Exception:
            pass
    model_fields = getattr(schema, "model_fields", None)
    if isinstance(model_fields, dict):
        return {
            name: str(getattr(field, "annotation", field))
            for name, field in model_fields.items()
        }
    return str(schema)


def _describe_tool(tool: Any) -> dict[str, Any]:
    """Record a tool's name, description and schema passed to bind_tools."""

    if isinstance(tool, dict):
        function = tool.get("function")
        source = function if isinstance(function, dict) else tool
        schema = source.get("parameters", source.get("args_schema"))
        return {
            "name": source.get("name"),
            "description": source.get("description", "") or "",
            "schema": _schema_summary(schema),
        }

    schema = getattr(tool, "args_schema", None)
    if schema is None:
        schema = getattr(tool, "args", None)
    return {
        "name": getattr(tool, "name", None),
        "description": getattr(tool, "description", "") or "",
        "schema": _schema_summary(schema),
    }


class FakeChatModel(BaseChatModel):
    """A fake chat model that returns scripted responses without network calls."""

    responses: list[AIMessage]
    received_messages: list[list[BaseMessage]] = []
    bind_tools_calls: list[list[dict[str, Any]]] = []
    response_index: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake-chat-model"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "FakeChatModel":
        """Record bound tools and accept tool binding for create_agent."""

        self.bind_tools_calls.append([_describe_tool(tool) for tool in tools])
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.received_messages.append(list(messages))

        if self.response_index >= len(self.responses):
            raise ValueError("No scripted fake responses remain.")

        response = self.responses[self.response_index]
        self.response_index += 1

        return ChatResult(
            generations=[ChatGeneration(message=response)]
        )
