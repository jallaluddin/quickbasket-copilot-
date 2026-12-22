from pathlib import Path

import pytest
from langchain_core.documents import Document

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

