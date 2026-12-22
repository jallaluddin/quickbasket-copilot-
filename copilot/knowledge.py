from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter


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

