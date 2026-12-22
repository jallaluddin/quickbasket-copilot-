from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from tests.fakes import FakeChatModel
import json
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams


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


def test_P3b_get_vector_client_cloud_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QDRANT_URL", "https://example.cloud.qdrant.io:6333")
    monkeypatch.setenv("QDRANT_API_KEY", "test-qdrant-key")

    import copilot.config as config

    calls: list[dict[str, object]] = []

    class RecordingQdrantClient:
        def __init__(self, **kwargs: object) -> None:
            calls.append(kwargs)

    monkeypatch.setattr(config, "QdrantClient", RecordingQdrantClient)

    result = config.get_vector_client()

    assert isinstance(result, RecordingQdrantClient)
    assert calls == [
        {"url": "https://example.cloud.qdrant.io:6333", "api_key": "test-qdrant-key"}
    ]


def test_P3c_get_vector_client_local_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("QDRANT_PATH", "qdrant_data")

    import copilot.config as config

    calls: list[dict[str, object]] = []

    class RecordingQdrantClient:
        def __init__(self, **kwargs: object) -> None:
            calls.append(kwargs)

    monkeypatch.setattr(config, "QdrantClient", RecordingQdrantClient)

    config.get_vector_client()

    assert calls == [{"path": "qdrant_data"}]


def test_P3d_config_rag_prints_embedding_length_and_qdrant_ok(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import copilot.config as config

    class FakeEmbeddings:
        def embed_query(self, text: str) -> list[float]:
            assert text
            return [0.0] * 64

    client = QdrantClient(":memory:")
    monkeypatch.setattr(config, "get_embeddings", lambda: FakeEmbeddings())
    monkeypatch.setattr(config, "get_vector_client", lambda: client)

    assert config.main(["rag"]) == 0

    output = capsys.readouterr().out
    assert "64" in output
    assert "Qdrant OK" in output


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


def test_P4b_memory_qdrant_is_in_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fakes import memory_qdrant

    monkeypatch.chdir(tmp_path)

    client = memory_qdrant()
    try:
        assert isinstance(client, QdrantClient)
        client.create_collection(
            collection_name="probe",
            vectors_config=VectorParams(size=4, distance=Distance.COSINE),
        )
        assert client.count(collection_name="probe").count == 0
        assert list(tmp_path.iterdir()) == []
    finally:
        client.close()
