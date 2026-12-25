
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


_TICKET_PRIORITIES = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}
_PRIORITY_RANK = {"low": 0, "normal": 1, "high": 2, "urgent": 3}
_PUBLIC_TICKET_FIELDS = (
    "ticket_id",
    "status",
    "summary",
    "order_id",
    "staff_reply",
)


class FakeTicketDesk:
    """Contract-compatible offline desk used until Feature 06 exists."""

    def __init__(self) -> None:
        self._tickets: list[dict[str, Any]] = []
        self._next_ticket = 1
        self.create_calls: list[dict[str, Any]] = []
        self.for_customer_calls: list[str] = []
        self.fail_create = False
        self.fail_for_customer = False

    def create(
        self,
        customer_id: str,
        reason: str,
        summary: str,
        category: str = "other",
        priority: str | None = None,
        order_id: str | None = None,
        chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create (or return an existing) open ticket using the desk contract."""

        call = {
            "customer_id": customer_id,
            "reason": reason,
            "summary": summary,
            "category": category,
            "priority": priority,
            "order_id": order_id,
            "chat_summary": chat_summary,
            "refund": refund,
        }
        self.create_calls.append(call)
        if self.fail_create:
            raise ConnectionError("Fake ticket desk create failed")

        for ticket in self._tickets:
            if ticket["customer_id"] != customer_id or ticket["status"] != "open":
                continue
            same_order = (
                order_id is not None and ticket["order_id"] == order_id
            )
            same_reason_without_order = (
                order_id is None
                and ticket["order_id"] is None
                and ticket["reason"] == reason
            )
            if same_order or same_reason_without_order:
                return {
                    "ok": True,
                    "ticket_id": ticket["ticket_id"],
                    "status": ticket["status"],
                    "existing": True,
                }

        default_priority = _TICKET_PRIORITIES.get(reason, "normal")
        chosen_priority = default_priority
        if priority in _PRIORITY_RANK:
            if _PRIORITY_RANK[priority] > _PRIORITY_RANK[default_priority]:
                chosen_priority = priority

        ticket_id = f"T-{self._next_ticket:04d}"
        self._next_ticket += 1
        self._tickets.append(
            {
                "ticket_id": ticket_id,
                "customer_id": customer_id,
                "reason": reason,
                "status": "open",
                "summary": summary,
                "order_id": order_id,
                "category": category,
                "priority": chosen_priority,
                "staff_reply": "",
                "chat_summary": chat_summary,
                "refund": refund,
            }
        )
        return {
            "ok": True,
            "ticket_id": ticket_id,
            "status": "open",
            "existing": False,
        }

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        """Return only the five customer-visible fields for this customer."""

        self.for_customer_calls.append(customer_id)
        if self.fail_for_customer:
            raise ConnectionError("Fake ticket desk lookup failed")
        return [
            {field: ticket[field] for field in _PUBLIC_TICKET_FIELDS}
            for ticket in self._tickets
            if ticket["customer_id"] == customer_id
        ]


def fake_detect_handover(text: str) -> str | None:
    """Offline stand-in for Feature 06 handover detection."""

    lowered = text.lower()
    if any(
        word in lowered
        for word in ("unsafe", "danger", "threat", "emergency", "harass", "abuse")
    ):
        return "safety"
    if any(word in lowered for word in ("lawyer", "legal", "court", "lawsuit")):
        return "legal"
    if any(
        phrase in lowered
        for phrase in (
            "talk to a person",
            "speak to a person",
            "real person",
            "human",
            "representative",
        )
    ):
        return "asked_for_human"
    return None


def ensure_fake_tickets_contract_if_missing() -> None:
    """Install a test-only ticket contract module while Feature 06 is absent."""

    import importlib
    import sys
    import types

    try:
        importlib.import_module("copilot.tickets")
        return
    except ModuleNotFoundError as error:
        if error.name != "copilot.tickets":
            raise

    module = types.ModuleType("copilot.tickets")

    class _UnavailableTicketDesk:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise RuntimeError("Feature 06 TicketDesk is not available in tests.")

    module.ticket_priorities = _TICKET_PRIORITIES  # type: ignore[attr-defined]
    module.REASONS = _TICKET_PRIORITIES  # type: ignore[attr-defined]
    module.detect_handover = fake_detect_handover  # type: ignore[attr-defined]
    module.TicketDesk = _UnavailableTicketDesk  # type: ignore[attr-defined]
    sys.modules["copilot.tickets"] = module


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
