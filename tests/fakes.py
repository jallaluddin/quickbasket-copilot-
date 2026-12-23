
import math
from types import SimpleNamespace
from typing import Any, Sequence

from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Return deterministic 64-number embeddings for offline tests."""

    return DeterministicFakeEmbedding(size=64)


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    """Return the cosine similarity of two vectors (0.0 for a zero vector)."""

    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


class FakeUpsertResult(dict):
    """Offline stand-in for Pinecone's upsert result.

    PineconeVectorStore calls `.get()` with no arguments, and tests may read
    the count by key, so `.get()` defaults to the upserted count.
    """

    def get(self, key: str = "upserted_count", default: Any = None) -> Any:
        return super().get(key, default)


class FakeNamespaceSummary:
    """Offline stand-in for Pinecone's per-namespace summary."""

    def __init__(self, vector_count: int) -> None:
        self.vector_count = vector_count


class FakeIndexStats:
    """Offline stand-in for Pinecone's index statistics response."""

    def __init__(self, dimension: int, counts: dict[str, int]) -> None:
        self.dimension = dimension
        self.namespaces = {
            name: FakeNamespaceSummary(count) for name, count in counts.items()
        }
        self.total_vector_count = sum(counts.values())


class FakePineconeIndex:
    """An offline double of the Pinecone Index methods the app uses.

    Vectors are stored by (namespace, id), scored with cosine similarity
    inside one namespace only, and every call is recorded. The double can be
    switched to raise, to report stale counts, or to hide a vector from
    search, so the rebuild checks can be tested without a network.
    """

    def __init__(self, dimension: int = 64) -> None:
        self.dimension = dimension
        # PineconeVectorStore reads index.config.host and .api_key on construction.
        self.config = SimpleNamespace(host="https://fake-index.pinecone.local", api_key=None)
        self.vectors: dict[tuple[str, str], dict[str, Any]] = {}
        self.calls: list[dict[str, Any]] = []
        self.raise_on: set[str] = set()
        self.stale_counts: list[dict[str, int]] = []
        self.hidden_from_search: set[str] = set()

    def fail_on(self, method: str) -> None:
        """Make the named method raise from now on."""

        self.raise_on.add(method)

    def _check(self, method: str) -> None:
        if method in self.raise_on:
            raise RuntimeError(f"Fake Pinecone failure in {method}")

    def _counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for namespace, _ in self.vectors:
            counts[namespace] = counts.get(namespace, 0) + 1
        return counts

    def upsert(
        self,
        vectors: Sequence[tuple[str, list[float], dict[str, Any]]] | None = None,
        namespace: str | None = None,
        async_req: bool = False,
        **kwargs: Any,
    ) -> dict[str, int]:
        """Store vectors locally and return a response with `.get()`."""

        self._check("upsert")
        namespace = namespace or ""
        stored = 0
        for vector_id, values, metadata in vectors or []:
            self.vectors[(namespace, vector_id)] = {
                "values": list(values),
                "metadata": dict(metadata),
            }
            stored += 1
        self.calls.append({"method": "upsert", "namespace": namespace, "count": stored})
        return FakeUpsertResult(upserted_count=stored)

    def query(
        self,
        vector: list[float],
        top_k: int = 10,
        include_metadata: bool = True,
        namespace: str | None = None,
        filter: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> dict[str, list[dict[str, Any]]]:
        """Return the closest vectors from one namespace, best first."""

        self._check("query")
        namespace = namespace or ""
        self.calls.append({"method": "query", "namespace": namespace, "top_k": top_k})

        matches: list[dict[str, Any]] = []
        for (stored_namespace, vector_id), item in self.vectors.items():
            if stored_namespace != namespace or vector_id in self.hidden_from_search:
                continue
            matches.append(
                {
                    "id": vector_id,
                    "score": _cosine_similarity(vector, item["values"]),
                    "metadata": dict(item["metadata"]) if include_metadata else {},
                }
            )

        matches.sort(key=lambda match: match["score"], reverse=True)
        return {"matches": matches[:top_k]}

    def delete(
        self,
        ids: list[str] | None = None,
        delete_all: bool = False,
        namespace: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Delete vectors only inside the given namespace."""

        self._check("delete")
        namespace = namespace or ""
        if delete_all:
            for key in [key for key in self.vectors if key[0] == namespace]:
                del self.vectors[key]
        else:
            for vector_id in ids or []:
                self.vectors.pop((namespace, vector_id), None)
        self.calls.append(
            {"method": "delete", "namespace": namespace, "delete_all": delete_all}
        )
        return {}

    def describe_index_stats(self, **kwargs: Any) -> FakeIndexStats:
        """Return dimension and per-namespace counts, honoring stale counts."""

        self._check("describe_index_stats")
        counts = self.stale_counts.pop(0) if self.stale_counts else self._counts()
        self.calls.append({"method": "describe_index_stats", "counts": dict(counts)})
        return FakeIndexStats(self.dimension, counts)


def fake_pinecone_index(dimension: int = 64) -> FakePineconeIndex:
    """Return an offline Pinecone index double for tests."""

    return FakePineconeIndex(dimension=dimension)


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
