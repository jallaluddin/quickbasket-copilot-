import hashlib
import time
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_pinecone import PineconeVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pinecone.db_data.index import Index

from copilot.logs import _sanitize_text, _secret_values

HELP_NAMESPACE = "quickbasket-help"
_POLL_INTERVAL_SECONDS = 0.05
_POLL_TIMEOUT_SECONDS = 10.0


def load_help_pages(folder: str = "data/help") -> list[Document]:
    """Load every Markdown help page as one Document with its file and title."""

    help_folder = Path(folder)
    if not help_folder.is_dir():
        raise FileNotFoundError(f"Help folder not found: {folder}")

    pages: list[Document] = []
    for path in sorted(help_folder.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        pages.append(
            Document(
                page_content=text,
                metadata={"file": path.name, "title": _page_title(text, path)},
            )
        )

    return pages


def _page_title(text: str, path: Path) -> str:
    """Return the first `# ` heading, or the file stem when the page has none."""

    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            if title:
                return title

    return path.stem


def split_pages(pages: list[Document], max_chars: int = 800) -> list[Document]:
    """Split each page at its `## ` sections, then by size with a small overlap."""

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chars,
        chunk_overlap=min(100, max_chars // 4),
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    chunks: list[Document] = []
    for page in pages:
        title = page.metadata.get("title", "")
        file = page.metadata.get("file", "")

        for heading, body in _page_sections(page.page_content, title):
            if not body:
                continue

            source = f"{title} › {heading}"
            for piece in splitter.split_text(body):
                if not piece.strip():
                    continue
                chunks.append(
                    Document(
                        page_content=piece,
                        metadata={
                            "file": file,
                            "title": title,
                            "heading": heading,
                            "source": source,
                        },
                    )
                )

    return chunks


def _page_sections(text: str, title: str) -> list[tuple[str, str]]:
    """Group a page's lines under their `## ` heading, dropping the title line."""

    heading = title
    lines: list[str] = []
    sections: list[tuple[str, str]] = []
    title_removed = False

    for line in text.splitlines():
        if line.startswith("## "):
            sections.append((heading, "\n".join(lines).strip()))
            heading = line[3:].strip()
            lines = []
        elif line.startswith("# ") and not title_removed:
            title_removed = True
        else:
            lines.append(line)

    sections.append((heading, "\n".join(lines).strip()))
    return sections


def _chunk_id(chunk: Document) -> str:
    """Return a stable vector id for a chunk (file, heading and text)."""

    key = "\x1f".join(
        [
            str(chunk.metadata.get("file", "")),
            str(chunk.metadata.get("heading", "")),
            chunk.page_content,
        ]
    )
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _namespace_count(client: Index, namespace: str) -> int:
    """Return how many vectors Pinecone reports in one namespace."""

    stats = client.describe_index_stats()
    namespaces = getattr(stats, "namespaces", None) or {}
    summary = namespaces.get(namespace)
    return 0 if summary is None else summary.vector_count


def _wait_for_count(
    client: Index,
    namespace: str,
    expected: int,
    timeout: float = _POLL_TIMEOUT_SECONDS,
) -> None:
    """Poll until a namespace holds exactly `expected` vectors, or time out."""

    deadline = time.monotonic() + timeout
    while True:
        count = _namespace_count(client, namespace)
        if count == expected:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f"Timed out waiting for namespace '{namespace}' to hold "
                f"{expected} vectors (last count: {count})."
            )
        time.sleep(_POLL_INTERVAL_SECONDS)


def _verify_searchable(
    client: Index,
    embeddings: Embeddings,
    expected: Document,
) -> None:
    """Confirm the first new chunk can be found by a real search."""

    store = PineconeVectorStore(
        index=client,
        embedding=embeddings,
        namespace=HELP_NAMESPACE,
    )
    matches = store.similarity_search_with_score(expected.page_content, k=1)
    if not matches:
        raise RuntimeError(
            "Rebuild verification failed: the newly indexed help chunk "
            "was not found by search."
        )

    document, _ = matches[0]
    if (
        document.id != _chunk_id(expected)
        or document.page_content != expected.page_content
    ):
        raise RuntimeError(
            "Rebuild verification failed: search returned different content "
            "than the newly indexed help chunk."
        )


def build_index(
    client: Index,
    embeddings: Embeddings,
    index_name: str,
    folder: str = "data/help",
) -> dict[str, int]:
    """Rebuild the help namespace of the dedicated Pinecone index."""

    pages = load_help_pages(folder)
    chunks = split_pages(pages)
    if not chunks:
        raise ValueError(f"No help chunks to index from {folder}.")

    dimension = len(embeddings.embed_documents([chunks[0].page_content])[0])
    stats = client.describe_index_stats()
    if stats.dimension != dimension:
        raise ValueError(
            f"PINECONE_INDEX_NAME: the index '{index_name}' has dimension "
            f"{stats.dimension}, but the embeddings have {dimension}."
        )

    if _namespace_count(client, HELP_NAMESPACE) > 0:
        client.delete(delete_all=True, namespace=HELP_NAMESPACE)
        _wait_for_count(client, HELP_NAMESPACE, 0)

    store = PineconeVectorStore(
        index=client,
        embedding=embeddings,
        namespace=HELP_NAMESPACE,
    )
    store.add_documents(chunks, ids=[_chunk_id(chunk) for chunk in chunks])

    _wait_for_count(client, HELP_NAMESPACE, len(chunks))
    _verify_searchable(client, embeddings, chunks[0])
    return {"pages": len(pages), "chunks": len(chunks)}


def _error_text(exc: Exception) -> str:
    """Describe a search failure without secrets or personal data."""

    reason = _sanitize_text(str(exc), _secret_values())
    return f"Help search is not available: {reason[:300]}"


class HelpSearch:
    """Search the help-center namespace of the dedicated Pinecone index."""

    def __init__(
        self,
        client: Index,
        embeddings: Embeddings,
        index_name: str,
        min_score: float = 0.6,
    ) -> None:
        self.client = client
        self.embeddings = embeddings
        self.index_name = index_name
        self.min_score = min_score

    def search(self, query: str) -> dict[str, Any]:
        """Return the three best help chunks for a question, or not found."""

        not_found: dict[str, Any] = {"found": False, "results": [], "error": None}
        if not query.strip():
            return not_found

        try:
            store = PineconeVectorStore(
                index=self.client,
                embedding=self.embeddings,
                namespace=HELP_NAMESPACE,
            )
            matches = store.similarity_search_with_score(query, k=3)
        except Exception as exc:
            return {"found": False, "results": [], "error": _error_text(exc)}

        results: list[dict[str, Any]] = []
        for document, score in matches:
            metadata = document.metadata
            text = metadata.pop("text", document.page_content)
            results.append(
                {
                    "text": text,
                    "source": metadata.get("source", ""),
                    "file": metadata.get("file", ""),
                    "score": score,
                }
            )

        results.sort(key=lambda item: item["score"], reverse=True)
        if not results or results[0]["score"] < self.min_score:
            return not_found

        return {"found": True, "results": results, "error": None}
