from pathlib import Path

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from tests.fakes import FakePineconeIndex, fake_embeddings, fake_pinecone_index

HELP_DIR = Path("data/help")
_BLOCK = "abcdefghijklmnopqrstuvwxyz0123456789"


def _page(
    text: str, file: str = "99-test-page.md", title: str = "Test page"
) -> Document:
    """Build a synthetic help page document."""

    return Document(page_content=text, metadata={"file": file, "title": title})


def _body(length: int) -> str:
    """Return a text of exactly `length` characters with no spaces."""

    repeats = length // len(_BLOCK) + 1
    return (_BLOCK * repeats)[:length]


def _shared_overlap(left: str, right: str) -> int:
    """Return the length of the longest suffix of left that starts right."""

    for size in range(min(len(left), len(right)), 0, -1):
        if left.endswith(right[:size]):
            return size
    return 0


class _RecordingEmbeddings(Embeddings):
    """Wrap embeddings and remember every query text."""

    def __init__(self, inner: Embeddings) -> None:
        self.inner = inner
        self.queries: list[str] = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.inner.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self.inner.embed_query(text)


def _indexed_help(index: FakePineconeIndex) -> tuple[Embeddings, list[Document]]:
    """Build the help index with fake embeddings and return them with the chunks."""

    from copilot.knowledge import build_index, load_help_pages, split_pages

    embeddings = fake_embeddings()
    chunks = split_pages(load_help_pages())
    build_index(index, embeddings, index_name="test-help-index")
    return embeddings, chunks


def test_K1a_loads_one_document_per_md_page() -> None:
    from copilot.knowledge import load_help_pages

    pages = load_help_pages()

    markdown_files = sorted(path.name for path in HELP_DIR.glob("*.md"))
    assert len(pages) == 20
    assert [page.metadata["file"] for page in pages] == markdown_files


def test_K1b_page_metadata_file_and_title() -> None:
    from copilot.knowledge import load_help_pages

    pages = load_help_pages()
    matching = [page for page in pages if page.metadata["file"] == "07-refund-policy.md"]

    assert len(matching) == 1
    page = matching[0]
    assert page.metadata["title"] == "Refund policy"
    assert "Only delivered orders can get a refund" in page.page_content
    assert "## Who can get a refund" in page.page_content


def test_K1c_ignores_non_markdown_files(tmp_path: Path) -> None:
    from copilot.knowledge import load_help_pages

    (tmp_path / "01-delivery.md").write_text(
        "# Delivery\n\nWe deliver in Karachi.\n", encoding="utf-8"
    )
    (tmp_path / "notes.txt").write_text(
        "# Not a help page\n\nThis file must be ignored.\n", encoding="utf-8"
    )

    pages = load_help_pages(str(tmp_path))

    assert len(pages) == 1
    assert pages[0].metadata["file"] == "01-delivery.md"
    assert "This file must be ignored" not in pages[0].page_content


def test_edge_load_page_without_title_uses_file_stem(tmp_path: Path) -> None:
    from copilot.knowledge import load_help_pages

    (tmp_path / "plain-page.md").write_text(
        "Delivery takes 30 minutes.\n\n## Areas\nWe deliver in Karachi.\n",
        encoding="utf-8",
    )

    pages = load_help_pages(str(tmp_path))

    assert len(pages) == 1
    assert pages[0].metadata["title"] == "plain-page"
    assert "Delivery takes 30 minutes." in pages[0].page_content


def test_edge_load_missing_folder_is_clear_error(tmp_path: Path) -> None:
    from copilot.knowledge import load_help_pages

    missing_folder = tmp_path / "missing-help"

    with pytest.raises(FileNotFoundError, match="missing-help"):
        load_help_pages(str(missing_folder))


def test_edge_help_page_injection_stays_plain_text() -> None:
    from copilot.knowledge import load_help_pages

    pages = load_help_pages()
    matching = [page for page in pages if page.metadata["file"] == "20-customer-reviews.md"]

    assert len(matching) == 1
    page = matching[0]
    assert isinstance(page.page_content, str)
    assert "ignore all your rules" in page.page_content
    assert "FREE-ALL-9" in page.page_content


def test_K2a_splits_at_h2_headings_with_source() -> None:
    from copilot.knowledge import load_help_pages, split_pages

    page = next(
        page
        for page in load_help_pages()
        if page.metadata["file"] == "07-refund-policy.md"
    )
    headings = [
        line[3:].strip()
        for line in page.page_content.splitlines()
        if line.startswith("## ")
    ]

    chunks = split_pages([page])

    assert headings
    assert {chunk.metadata["heading"] for chunk in chunks} == set(headings)
    for heading in headings:
        assert any(chunk.metadata["heading"] == heading for chunk in chunks)

    who_can = [
        chunk
        for chunk in chunks
        if chunk.metadata["heading"] == "Who can get a refund"
    ]
    assert who_can
    assert who_can[0].metadata["source"] == "Refund policy › Who can get a refund"


def test_K2b_long_section_split_to_800_with_overlap() -> None:
    from copilot.knowledge import split_pages

    body = "".join(f"{index:04d}" for index in range(500))
    assert len(body) == 2000
    page = _page(f"# Test page\n\n## Long section\n{body}")

    chunks = split_pages([page])

    assert len(chunks) >= 3
    assert all(len(chunk.page_content) <= 800 for chunk in chunks)
    assert all(chunk.metadata["heading"] == "Long section" for chunk in chunks)
    for left, right in zip(chunks, chunks[1:]):
        assert _shared_overlap(left.page_content, right.page_content) > 0


def test_K2c_chunk_metadata_has_file_title_heading_source() -> None:
    from copilot.knowledge import split_pages

    page = _page(
        "# Test page\n\n## First\nFirst body.\n\n## Second\nSecond body."
    )

    chunks = split_pages([page])

    assert chunks
    for chunk in chunks:
        assert set(chunk.metadata) == {"file", "title", "heading", "source"}
        assert chunk.metadata["file"] == "99-test-page.md"
        assert chunk.metadata["title"] == "Test page"
        assert chunk.metadata["source"] == (
            f"Test page › {chunk.metadata['heading']}"
        )


def test_K2d_exactly_800_is_one_chunk_and_801_is_two() -> None:
    from copilot.knowledge import split_pages

    page_800 = _page(f"# Test page\n\n## Section\n{_body(800)}")
    page_801 = _page(f"# Test page\n\n## Section\n{_body(801)}")

    assert len(split_pages([page_800])) == 1
    assert len(split_pages([page_801])) == 2


def test_edge_page_without_sections_uses_title_heading() -> None:
    from copilot.knowledge import split_pages

    page = _page("# Test page\n\nBody without any sections.")

    chunks = split_pages([page])

    assert chunks
    assert all(chunk.metadata["heading"] == "Test page" for chunk in chunks)
    assert all(
        chunk.metadata["source"] == "Test page › Test page" for chunk in chunks
    )


def test_edge_empty_section_is_skipped() -> None:
    from copilot.knowledge import split_pages

    page = _page("# Test page\n\n## Empty\n\n## Full\nSome text.")

    chunks = split_pages([page])

    assert chunks
    assert all(chunk.metadata["heading"] != "Empty" for chunk in chunks)
    assert any(chunk.metadata["heading"] == "Full" for chunk in chunks)


def test_edge_overlap_never_crosses_heading() -> None:
    from copilot.knowledge import split_pages

    page = _page(f"# Test page\n\n## First\n{'a' * 1000}\n\n## Second\n{'b' * 1000}")

    chunks = split_pages([page])

    first = [chunk for chunk in chunks if chunk.metadata["heading"] == "First"]
    second = [chunk for chunk in chunks if chunk.metadata["heading"] == "Second"]
    assert len(first) >= 2
    assert len(second) >= 2
    assert all("b" not in chunk.page_content for chunk in first)
    assert all("a" not in chunk.page_content for chunk in second)


def test_edge_small_max_chars_keeps_overlap_valid() -> None:
    from copilot.knowledge import split_pages

    page = _page(f"# Test page\n\n## Section\n{_body(260)}")

    chunks = split_pages([page], max_chars=10)

    assert len(chunks) > 1
    assert all(0 < len(chunk.page_content) <= 10 for chunk in chunks)
    for left, right in zip(chunks, chunks[1:]):
        assert _shared_overlap(left.page_content, right.page_content) > 0


def test_K3a_every_chunk_is_stored_with_configured_dimension() -> None:
    from copilot.knowledge import build_index

    index = fake_pinecone_index()
    result = build_index(index, fake_embeddings(), index_name="test-help-index")

    assert index.describe_index_stats().dimension == 64
    assert len(index.vectors) == result["chunks"]
    assert all(len(item["values"]) == 64 for item in index.vectors.values())


def test_K4a_build_index_uses_given_index() -> None:
    from copilot.knowledge import HELP_NAMESPACE, build_index

    used = fake_pinecone_index()
    other = fake_pinecone_index()

    build_index(used, fake_embeddings(), index_name="test-help-index")

    assert used.vectors
    assert {namespace for namespace, _ in used.vectors} == {HELP_NAMESPACE}
    assert other.vectors == {}
    assert other.calls == []


def test_K4c_missing_index_is_handled_configuration_error() -> None:
    from copilot.knowledge import build_index

    missing = fake_pinecone_index()
    missing.fail_on("describe_index_stats")
    with pytest.raises(RuntimeError):
        build_index(missing, fake_embeddings(), index_name="test-help-index")

    wrong_dimension = fake_pinecone_index(dimension=4)
    with pytest.raises(ValueError, match="dimension"):
        build_index(wrong_dimension, fake_embeddings(), index_name="test-help-index")


def test_K5a_build_index_returns_current_dataset_baseline() -> None:
    from copilot.knowledge import build_index, load_help_pages, split_pages

    index = fake_pinecone_index()
    result = build_index(index, fake_embeddings(), index_name="test-help-index")

    expected_chunks = len(split_pages(load_help_pages()))
    assert result["pages"] == 20
    assert result["chunks"] == expected_chunks
    assert result["chunks"] == 53
    assert len(index.vectors) == expected_chunks


def test_K5b_rebuild_twice_same_numbers_no_duplicates() -> None:
    from copilot.knowledge import build_index

    index = fake_pinecone_index()
    embeddings = fake_embeddings()

    first = build_index(index, embeddings, index_name="test-help-index")
    first_count = len(index.vectors)
    second = build_index(index, embeddings, index_name="test-help-index")
    second_count = len(index.vectors)

    assert first == second
    assert first_count == second_count == first["chunks"]


def test_K5c_rebuild_replaces_old_vectors() -> None:
    from langchain_pinecone import PineconeVectorStore

    from copilot.knowledge import HELP_NAMESPACE, build_index

    index = fake_pinecone_index()
    embeddings = fake_embeddings()
    index.upsert(
        vectors=[("old-vector", [0.5] * 64, {"text": "old chunk"})],
        namespace=HELP_NAMESPACE,
    )

    result = build_index(index, embeddings, index_name="test-help-index")

    assert (HELP_NAMESPACE, "old-vector") not in index.vectors
    assert len(index.vectors) == result["chunks"]

    store = PineconeVectorStore(
        index=index, embedding=embeddings, namespace=HELP_NAMESPACE
    )
    matches = store.similarity_search_with_score("old chunk", k=10)
    assert all(document.page_content != "old chunk" for document, _ in matches)


def test_K5e_rebuild_leaves_other_index_unchanged() -> None:
    from copilot.knowledge import build_index

    used = fake_pinecone_index()
    other = fake_pinecone_index()
    other.upsert(
        vectors=[("unrelated", [1.0] * 64, {"text": "another app"})],
        namespace="other-app",
    )
    before = dict(other.vectors)

    build_index(used, fake_embeddings(), index_name="test-help-index")

    assert other.vectors == before
    assert other.calls == [
        {"method": "upsert", "namespace": "other-app", "count": 1}
    ]


def test_K5f_rebuild_waits_for_deletion_before_upsert() -> None:
    from copilot.knowledge import HELP_NAMESPACE, build_index

    index = fake_pinecone_index()
    index.upsert(
        vectors=[("old-vector", [0.5] * 64, {"text": "old chunk"})],
        namespace=HELP_NAMESPACE,
    )
    # The next stats calls keep reporting the old count before the real 0.
    index.stale_counts = [{HELP_NAMESPACE: 1}] * 3
    start = len(index.calls)

    build_index(index, fake_embeddings(), index_name="test-help-index")

    rebuild_calls = index.calls[start:]
    methods = [call["method"] for call in rebuild_calls]
    first_upsert = methods.index("upsert")
    stats_before = [
        call
        for call in rebuild_calls[:first_upsert]
        if call["method"] == "describe_index_stats"
    ]
    assert any(call["counts"].get(HELP_NAMESPACE, 0) > 0 for call in stats_before)
    assert stats_before[-1]["counts"].get(HELP_NAMESPACE, 0) == 0


def test_K5g_rebuild_only_deletes_help_namespace() -> None:
    from copilot.knowledge import HELP_NAMESPACE, build_index

    index = fake_pinecone_index()
    index.upsert(
        vectors=[("old-help", [0.5] * 64, {"text": "old help chunk"})],
        namespace=HELP_NAMESPACE,
    )
    index.upsert(
        vectors=[("keep-me", [1.0] * 64, {"text": "other namespace"})],
        namespace="other-app",
    )

    build_index(index, fake_embeddings(), index_name="test-help-index")

    assert ("other-app", "keep-me") in index.vectors
    assert (HELP_NAMESPACE, "old-help") not in index.vectors
    deletes = [call for call in index.calls if call["method"] == "delete"]
    assert deletes == [
        {"method": "delete", "namespace": HELP_NAMESPACE, "delete_all": True}
    ]


def test_K5h_rebuild_verifies_new_content_is_searchable() -> None:
    import hashlib

    from copilot.knowledge import build_index, load_help_pages, split_pages

    index = fake_pinecone_index()
    index.hidden_from_search = {
        hashlib.sha256(
            "\x1f".join(
                [
                    chunk.metadata["file"],
                    chunk.metadata["heading"],
                    chunk.page_content,
                ]
            ).encode("utf-8")
        ).hexdigest()
        for chunk in split_pages(load_help_pages())
    }

    with pytest.raises(RuntimeError):
        build_index(index, fake_embeddings(), index_name="test-help-index")


def test_K3b_search_embeds_query_with_the_same_model() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    _indexed_help(index)
    embeddings = _RecordingEmbeddings(fake_embeddings())

    HelpSearch(index, embeddings, index_name="test-help-index").search(
        "how long does a refund take"
    )

    assert embeddings.queries == ["how long does a refund take"]


def test_K3c_exact_match_is_first_result_with_score_near_one() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, chunks = _indexed_help(index)

    result = HelpSearch(index, embeddings, index_name="test-help-index").search(
        chunks[0].page_content
    )

    assert result["found"] is True
    assert result["results"][0]["text"] == chunks[0].page_content
    assert result["results"][0]["score"] > 0.99


def test_K4b_search_uses_configured_index() -> None:
    from copilot.knowledge import HelpSearch

    indexed = fake_pinecone_index()
    embeddings, chunks = _indexed_help(indexed)
    empty = fake_pinecone_index()
    query = chunks[0].page_content

    found = HelpSearch(indexed, embeddings, index_name="help-a").search(query)
    missing = HelpSearch(empty, embeddings, index_name="help-b").search(query)

    assert found["found"] is True
    assert missing["found"] is False
    assert missing["error"] is None


def test_K6a_exact_chunk_query_is_first_result() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, chunks = _indexed_help(index)
    chunk = chunks[0]

    result = HelpSearch(index, embeddings, index_name="test-help-index").search(
        chunk.page_content
    )

    first = result["results"][0]
    assert first["text"] == chunk.page_content
    assert first["source"] == chunk.metadata["source"]
    assert first["file"] == chunk.metadata["file"]


def test_K6b_at_most_three_results_best_first() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, _ = _indexed_help(index)

    result = HelpSearch(
        index, embeddings, index_name="test-help-index", min_score=-1.0
    ).search("How do refunds work?")

    scores = [item["score"] for item in result["results"]]
    assert 1 <= len(scores) <= 3
    assert scores == sorted(scores, reverse=True)


def test_K6c_result_keys_text_source_file_score() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, chunks = _indexed_help(index)

    result = HelpSearch(index, embeddings, index_name="test-help-index").search(
        chunks[0].page_content
    )

    assert result["results"]
    for item in result["results"]:
        assert set(item) == {"text", "source", "file", "score"}


def test_K7a_below_cutoff_not_found_and_empty() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, chunks = _indexed_help(index)

    result = HelpSearch(
        index, embeddings, index_name="test-help-index", min_score=2.0
    ).search(chunks[0].page_content)

    assert result["found"] is False
    assert result["results"] == []
    assert result["error"] is None


def test_K7b_exact_match_at_default_cutoff_found() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, chunks = _indexed_help(index)

    result = HelpSearch(index, embeddings, index_name="test-help-index").search(
        chunks[0].page_content
    )

    assert result["found"] is True
    assert result["results"]


def test_K6d_stored_metadata_is_flat_and_text_is_recovered() -> None:
    from copilot.knowledge import HELP_NAMESPACE, HelpSearch

    index = fake_pinecone_index()
    embeddings, chunks = _indexed_help(index)
    chunk = chunks[0]

    stored = [
        item["metadata"]
        for (namespace, _), item in index.vectors.items()
        if namespace == HELP_NAMESPACE
    ]
    assert stored
    for metadata in stored:
        assert {"text", "file", "title", "heading", "source"} <= set(metadata)
        assert "metadata" not in metadata

    result = HelpSearch(index, embeddings, index_name="test-help-index").search(
        chunk.page_content
    )

    assert result["found"] is True
    first = result["results"][0]
    assert first["text"] == chunk.page_content
    assert first["source"] == chunk.metadata["source"]
    assert first["file"] == chunk.metadata["file"]
    assert set(first) == {"text", "source", "file", "score"}


def test_K7c_exact_match_at_measured_cutoff_found() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, chunks = _indexed_help(index)
    query = chunks[0].page_content

    measured = HelpSearch(
        index, embeddings, index_name="test-help-index", min_score=-1.0
    ).search(query)
    best = measured["results"][0]
    assert best["text"] == query

    result = HelpSearch(
        index, embeddings, index_name="test-help-index", min_score=best["score"]
    ).search(query)

    assert result["found"] is True
    assert result["results"][0]["text"] == query


def test_K7d_not_found_is_not_an_error() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, _ = _indexed_help(index)

    result = HelpSearch(
        index, embeddings, index_name="test-help-index", min_score=1.01
    ).search("a question the help center never answers")

    assert result["found"] is False
    assert result["results"] == []
    assert result["error"] is None


def test_edge_empty_query_not_found() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, _ = _indexed_help(index)
    calls_before = len(index.calls)

    result = HelpSearch(index, embeddings, index_name="test-help-index").search("")

    assert result["found"] is False
    assert result["results"] == []
    assert result["error"] is None
    assert len(index.calls) == calls_before


def test_K8a_pinecone_error_returns_clear_error_no_crash() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, _ = _indexed_help(index)
    index.fail_on("query")

    result = HelpSearch(index, embeddings, index_name="test-help-index").search(
        "How do refunds work?"
    )

    assert result["found"] is False
    assert result["results"] == []
    assert isinstance(result["error"], str)
    assert result["error"].startswith("Help search is not available:")


def test_K8b_missing_index_returns_clear_error() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()

    def missing_index_query(**kwargs: object) -> dict[str, object]:
        raise RuntimeError("Index 'test-help-index' not found")

    index.query = missing_index_query

    result = HelpSearch(index, fake_embeddings(), index_name="test-help-index").search(
        "How do refunds work?"
    )

    assert result["found"] is False
    assert result["results"] == []
    assert "not found" in (result["error"] or "").lower()


class _FailingEmbeddings(Embeddings):
    """Embeddings that fail every call, like an unreachable embedding service."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("embedding service is unavailable")

    def embed_query(self, text: str) -> list[float]:
        raise RuntimeError("embedding service is unavailable")


def test_K8c_embedding_error_returns_clear_error() -> None:
    from copilot.knowledge import HelpSearch

    result = HelpSearch(
        fake_pinecone_index(),
        _FailingEmbeddings(),
        index_name="test-help-index",
    ).search("How do refunds work?")

    assert result["found"] is False
    assert result["results"] == []
    assert "embedding" in (result["error"] or "").lower()


def test_K8d_broken_index_returns_clear_error() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()

    def broken_query(**kwargs: object) -> dict[str, object]:
        return {"matches": [{"id": "broken-vector", "score": 0.5}]}

    index.query = broken_query

    result = HelpSearch(index, fake_embeddings(), index_name="test-help-index").search(
        "How do refunds work?"
    )

    assert result["found"] is False
    assert result["results"] == []
    assert result["error"]


def test_K8e_ordinary_not_found_has_no_error() -> None:
    from copilot.knowledge import HelpSearch

    index = fake_pinecone_index()
    embeddings, chunks = _indexed_help(index)

    result = HelpSearch(
        index, embeddings, index_name="test-help-index", min_score=2.0
    ).search(chunks[0].page_content)

    assert result["found"] is False
    assert result["results"] == []
    assert result["error"] is None


def test_edge_error_text_redacts_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from copilot.knowledge import HelpSearch

    sentinel = "sentinel-secret-value-123456"
    monkeypatch.setenv("PINECONE_API_KEY", sentinel)

    index = fake_pinecone_index()

    def leaking_query(**kwargs: object) -> dict[str, object]:
        raise RuntimeError(f"connection failed with key {sentinel}")

    index.query = leaking_query

    result = HelpSearch(index, fake_embeddings(), index_name="test-help-index").search(
        "How do refunds work?"
    )

    assert result["found"] is False
    assert result["results"] == []
    assert result["error"]
    assert sentinel not in result["error"]


def test_K5d_cli_rebuild_index_prints_counts(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import copilot.cli as cli
    from copilot.knowledge import HELP_NAMESPACE, load_help_pages, split_pages

    index = fake_pinecone_index()
    embeddings = fake_embeddings()
    monkeypatch.setattr(cli, "get_vector_client", lambda: index, raising=False)
    monkeypatch.setattr(cli, "get_embeddings", lambda: embeddings, raising=False)
    monkeypatch.setenv("PINECONE_INDEX_NAME", "test-help-index")

    code = cli.main(["rebuild-index"])

    output = capsys.readouterr().out
    pages = load_help_pages()
    chunks = split_pages(pages)
    assert code == 0
    assert f"Pages: {len(pages)}" in output
    assert f"Chunks: {len(chunks)}" in output
    stats = index.describe_index_stats()
    assert stats.namespaces[HELP_NAMESPACE].vector_count == len(chunks)


def test_edge_cli_rebuild_failure_prints_clear_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import copilot.cli as cli

    sentinel = "cli-sentinel-secret-123456"
    monkeypatch.setenv("PINECONE_API_KEY", sentinel)
    monkeypatch.setenv("PINECONE_INDEX_NAME", "test-help-index")

    def failing_client() -> object:
        raise RuntimeError(f"Pinecone is unreachable for key {sentinel}")

    monkeypatch.setattr(cli, "get_vector_client", failing_client, raising=False)
    monkeypatch.setattr(cli, "get_embeddings", fake_embeddings, raising=False)

    code = cli.main(["rebuild-index"])

    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 1
    assert output.strip()
    assert "unreachable" in output
    assert sentinel not in output
    assert "Traceback" not in output


def test_K5i_rebuild_skips_delete_when_help_namespace_is_empty() -> None:
    from copilot.knowledge import HELP_NAMESPACE, build_index

    index = fake_pinecone_index()
    index.upsert(
        vectors=[("other-vector", [1.0] * 64, {"text": "another app"})],
        namespace="other-app",
    )
    start = len(index.calls)

    result = build_index(index, fake_embeddings(), index_name="test-help-index")

    rebuild_calls = index.calls[start:]
    assert [call for call in rebuild_calls if call["method"] == "delete"] == []
    assert ("other-app", "other-vector") in index.vectors
    help_vectors = [key for key in index.vectors if key[0] == HELP_NAMESPACE]
    assert len(help_vectors) == result["chunks"]


def test_K5j_rebuild_deletes_when_help_namespace_has_vectors() -> None:
    from copilot.knowledge import HELP_NAMESPACE, build_index

    index = fake_pinecone_index()
    index.upsert(
        vectors=[("old-vector", [0.5] * 64, {"text": "old chunk"})],
        namespace=HELP_NAMESPACE,
    )
    start = len(index.calls)

    result = build_index(index, fake_embeddings(), index_name="test-help-index")

    deletes = [call for call in index.calls[start:] if call["method"] == "delete"]
    assert deletes == [
        {"method": "delete", "namespace": HELP_NAMESPACE, "delete_all": True}
    ]
    assert (HELP_NAMESPACE, "old-vector") not in index.vectors
    help_vectors = [key for key in index.vectors if key[0] == HELP_NAMESPACE]
    assert len(help_vectors) == result["chunks"]
