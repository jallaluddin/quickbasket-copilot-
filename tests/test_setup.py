from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from tests.fakes import FakeChatModel
import json
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding


def test_data_files_load():
    data_dir = Path("data")

    with open(data_dir / "orders.json", encoding="utf-8") as file:
        orders = json.load(file)

    with open(data_dir / "products.json", encoding="utf-8") as file:
        products = json.load(file)

    assert len(orders) == 25
    assert len(products) == 20


def test_settings_read_from_environment(monkeypatch):
    monkeypatch.setenv("STORE_TODAY", "2026-12-18")

    from copilot.config import store_today

    assert store_today() == "2026-12-18"


def test_fake_model_works_with_agent_and_tool():
    @tool
    def lookup_item(item: str) -> str:
        """Look up an item in the store."""
        return f"{item} is available."

    fake_model = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "lookup_item",
                        "args": {"item": "milk"},
                        "id": "call_1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="Milk is available."),
        ]
    )

    agent = create_agent(fake_model, tools=[lookup_item])

    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Is milk available?"}]}
    )

    assert "Milk is available." in result["messages"][-1].content
    assert len(fake_model.received_messages) == 2


def test_P3a_get_embeddings_reads_model_and_dim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "768")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")

    import copilot.config as config

    calls: list[dict[str, object]] = []

    class RecordingEmbeddings:
        def __init__(self, **kwargs: object) -> None:
            calls.append(kwargs)

    monkeypatch.setattr(config, "GoogleGenerativeAIEmbeddings", RecordingEmbeddings)

    result = config.get_embeddings()

    assert isinstance(result, RecordingEmbeddings)
    assert len(calls) == 1
    assert calls[0]["model"] == "gemini-embedding-001"
    assert calls[0]["output_dimensionality"] == 768
    assert calls[0]["google_api_key"] == "test-key"
    assert "task_type" not in calls[0]


def test_P3b_get_vector_client_uses_configured_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PINECONE_API_KEY", "test-pinecone-key")
    monkeypatch.setenv("PINECONE_INDEX_NAME", "test-help-index")
    monkeypatch.setenv("EMBEDDING_DIM", "768")

    import copilot.config as config

    created_with: list[dict[str, object]] = []
    described: list[str] = []
    opened: list[str] = []

    class FakeIndex:
        pass

    class FakeDescription:
        dimension = 768
        metric = "cosine"

    class RecordingPinecone:
        def __init__(self, **kwargs: object) -> None:
            created_with.append(kwargs)

        def describe_index(self, name: str) -> FakeDescription:
            described.append(name)
            return FakeDescription()

        def Index(self, name: str) -> FakeIndex:  # noqa: N802 - Pinecone SDK name
            opened.append(name)
            return FakeIndex()

    monkeypatch.setattr(config, "Pinecone", RecordingPinecone)

    result = config.get_vector_client()

    assert isinstance(result, FakeIndex)
    assert created_with
    assert all(call["api_key"] == "test-pinecone-key" for call in created_with)
    assert described == ["test-help-index"]
    assert opened == ["test-help-index"]


def test_P3c_get_vector_client_missing_or_wrong_index_is_clear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PINECONE_API_KEY", "test-pinecone-key")
    monkeypatch.setenv("PINECONE_INDEX_NAME", "test-help-index")
    monkeypatch.setenv("EMBEDDING_DIM", "768")

    import copilot.config as config

    class FakeDescription:
        def __init__(self, dimension: int, metric: str) -> None:
            self.dimension = dimension
            self.metric = metric

    class BasePinecone:
        def __init__(self, **kwargs: object) -> None:
            pass

        def describe_index(self, name: str) -> FakeDescription:
            raise RuntimeError("index not found")

        def Index(self, name: str) -> object:  # noqa: N802 - Pinecone SDK name
            raise AssertionError("an invalid index must not be opened")

    monkeypatch.setattr(config, "Pinecone", BasePinecone)
    with pytest.raises(ValueError, match="PINECONE_INDEX_NAME"):
        config.get_vector_client()

    class WrongDimensionPinecone(BasePinecone):
        def describe_index(self, name: str) -> FakeDescription:
            return FakeDescription(dimension=384, metric="cosine")

    monkeypatch.setattr(config, "Pinecone", WrongDimensionPinecone)
    with pytest.raises(ValueError, match="PINECONE_INDEX_NAME"):
        config.get_vector_client()

    class WrongMetricPinecone(BasePinecone):
        def describe_index(self, name: str) -> FakeDescription:
            return FakeDescription(dimension=768, metric="dotproduct")

    monkeypatch.setattr(config, "Pinecone", WrongMetricPinecone)
    with pytest.raises(ValueError, match="PINECONE_INDEX_NAME"):
        config.get_vector_client()


def test_P3d_config_rag_prints_embedding_length_and_pinecone_ok(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "64")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.setenv("PINECONE_API_KEY", "test-pinecone-key")
    monkeypatch.setenv("PINECONE_INDEX_NAME", "test-help-index")

    import copilot.config as config

    class FakeEmbeddings:
        def __init__(self, **kwargs: object) -> None:
            pass

        def embed_query(self, text: str) -> list[float]:
            assert text
            return [0.0] * 64

    class FakeIndex:
        def describe_index_stats(self) -> object:
            return object()

        def close(self) -> None:
            pass

    class FakeDescription:
        dimension = 64
        metric = "cosine"

    class FakePinecone:
        def __init__(self, **kwargs: object) -> None:
            pass

        def describe_index(self, name: str) -> FakeDescription:
            return FakeDescription()

        def Index(self, name: str) -> FakeIndex:  # noqa: N802 - Pinecone SDK name
            return FakeIndex()

    monkeypatch.setattr(config, "GoogleGenerativeAIEmbeddings", FakeEmbeddings)
    monkeypatch.setattr(config, "Pinecone", FakePinecone)

    assert config.main(["rag"]) == 0

    output = capsys.readouterr().out
    assert "64" in output
    assert "Pinecone OK" in output


def test_P3e_missing_embedding_setting_is_clear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import copilot.config as config

    class MustNotConstruct:
        def __init__(self, **kwargs: object) -> None:
            raise AssertionError(
                "embeddings must not be created when a setting is missing"
            )

    monkeypatch.setattr(config, "GoogleGenerativeAIEmbeddings", MustNotConstruct)

    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    with pytest.raises(ValueError, match="EMBEDDING_MODEL"):
        config.get_embeddings()

    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        config.get_embeddings()


def test_P4a_fake_embeddings_is_deterministic_64() -> None:
    from tests.fakes import fake_embeddings

    embeddings = fake_embeddings()
    first = embeddings.embed_query("Fresh milk")
    second = embeddings.embed_query("Fresh milk")
    other = embeddings.embed_query("Delivery fee")

    assert isinstance(embeddings, DeterministicFakeEmbedding)
    assert len(first) == 64
    assert first == second
    assert first != other


def test_P4b_fake_pinecone_index_is_offline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pinecone

    def no_client(*args: object, **kwargs: object) -> None:
        raise AssertionError("the fake must not create a Pinecone client")

    monkeypatch.setattr(pinecone, "Pinecone", no_client)

    from tests.fakes import fake_pinecone_index

    index = fake_pinecone_index()

    result = index.upsert(
        vectors=[("chunk-1", [1.0, 0.0], {"text": "Fresh milk"})],
        namespace="help",
        async_req=True,
    )
    assert result.get("upserted_count") == 1

    match = index.query(vector=[1.0, 0.0], top_k=1, namespace="help")["matches"][0]
    assert match["id"] == "chunk-1"
    assert match["metadata"]["text"] == "Fresh milk"
    assert match["score"] == pytest.approx(1.0)

    # Namespaces are isolated: nothing leaks into another namespace.
    assert index.query(vector=[1.0, 0.0], top_k=1, namespace="other")["matches"] == []

    # The same id in another namespace does not overwrite the first one.
    index.upsert(
        vectors=[("chunk-1", [0.0, 1.0], {"text": "Delivery fee"})],
        namespace="other",
    )
    first = index.query(vector=[1.0, 0.0], top_k=1, namespace="help")["matches"][0]
    second = index.query(vector=[0.0, 1.0], top_k=1, namespace="other")["matches"][0]
    assert first["metadata"]["text"] == "Fresh milk"
    assert second["metadata"]["text"] == "Delivery fee"

    stats = index.describe_index_stats()
    assert stats.dimension == 64
    assert stats.namespaces["help"].vector_count == 1
    assert stats.namespaces["other"].vector_count == 1

    index.delete(delete_all=True, namespace="help")
    assert index.query(vector=[1.0, 0.0], top_k=1, namespace="help")["matches"] == []
    assert index.query(vector=[0.0, 1.0], top_k=1, namespace="other")["matches"]
