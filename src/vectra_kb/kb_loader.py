"""Read KB markdown files and split them into chunks.

Chunking rules
--------------
* Split on ``## `` headings. Text before the first ``##`` becomes an "Overview" chunk.
* Every chunk is prefixed with ``<title> > <section>`` so it is self-describing.
* Articles in this KB are short, so a section is normally one chunk. If a section is longer than
  ``max_chars`` it is split on blank lines, but a markdown table is ALWAYS kept in one piece
  (the SLA table in KB-003 and the error-code table in KB-007 must never be cut in half).
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .models import Chunk, Document

REQUIRED_FIELDS = ("doc_id", "title", "status", "effective_date")
_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", re.DOTALL)


class KBFormatError(ValueError):
    """A KB file is missing its header or required metadata."""


def parse_document(path: Path) -> Document:
    text = path.read_text(encoding="utf-8")
    match = _FRONT_MATTER.match(text)
    if not match:
        raise KBFormatError(f"{path.name}: missing '---' front-matter header")
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        if not sep:
            raise KBFormatError(f"{path.name}: bad header line {line!r}")
        meta[key.strip()] = value.strip()
    missing = [f for f in REQUIRED_FIELDS if not meta.get(f)]
    if missing:
        raise KBFormatError(f"{path.name}: missing header fields {missing}")
    try:
        effective = date.fromisoformat(meta["effective_date"])
    except ValueError as exc:
        raise KBFormatError(f"{path.name}: effective_date must be YYYY-MM-DD") from exc
    return Document(
        doc_id=meta["doc_id"],
        title=meta["title"],
        status=meta["status"].lower(),
        effective_date=effective,
        owner=meta.get("owner", ""),
        body=match.group(2).strip(),
        source=path,
        superseded_by=meta.get("superseded_by"),
        supersedes=meta.get("supersedes"),
    )


def load_documents(kb_dir: Path) -> list[Document]:
    files = sorted(kb_dir.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"No .md files found in {kb_dir}")
    docs = [parse_document(p) for p in files]
    ids = [d.doc_id for d in docs]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise KBFormatError(f"Duplicate doc_id values: {sorted(dupes)}")
    return docs


def _split_sections(body: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    heading, buf = "Overview", []

    def flush() -> None:
        text = "\n".join(buf).strip()
        if text:
            sections.append((heading, text))

    for line in body.splitlines():
        if line.startswith("## "):
            flush()
            heading, buf = line[3:].strip(), []
        elif line.startswith("# "):
            continue  # H1 duplicates the title, which we add ourselves
        else:
            buf.append(line)
    flush()
    return sections


def _is_table(block: str) -> bool:
    lines = [ln for ln in block.splitlines() if ln.strip()]
    return bool(lines) and all(ln.lstrip().startswith("|") for ln in lines)


def _split_oversized(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    parts: list[str] = []
    current = ""
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        candidate = f"{current}\n\n{block}" if current else block
        if len(candidate) <= max_chars or not current:
            current = candidate
        else:
            parts.append(current)
            current = block
        if _is_table(block) and len(current) > max_chars:
            # A table that exceeds the limit stays whole rather than being cut.
            parts.append(current)
            current = ""
    if current:
        parts.append(current)
    return parts


def chunk_document(doc: Document, max_chars: int = 1800) -> list[Chunk]:
    chunks: list[Chunk] = []
    for heading, text in _split_sections(doc.body):
        for part in _split_oversized(text, max_chars):
            chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}#{len(chunks)}",
                    doc_id=doc.doc_id,
                    title=doc.title,
                    status=doc.status,
                    effective_date=doc.effective_date,
                    section=heading,
                    content=f"{doc.title} > {heading}\n{part}",
                )
            )
    return chunks
