"""Read an Obsidian vault: frontmatter, dates, tags, wikilinks, and heading-aware chunks."""
import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import yaml

SKIP_DIRS = {".obsidian", ".trash", ".git"}
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".pdf")

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
DATE_IN_NAME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
INLINE_TAG_RE = re.compile(r"(?<![\w/#&])#([A-Za-z][\w/-]*)")
EMBED_RE = re.compile(r"!\[\[([^\]]+)\]\]")
WIKILINK_RE = re.compile(r"\[\[([^\]|#]*)(?:#([^\]|]*))?(?:\|([^\]]+))?\]\]")
OBSIDIAN_COMMENT_RE = re.compile(r"%%.*?%%", re.DOTALL)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


@dataclass
class Note:
    path: str          # path relative to the vault, e.g. "Daily/2025-03-04.md"
    title: str         # file name without .md
    body: str          # markdown with frontmatter removed and links flattened
    note_date: date
    tags: list
    content_hash: str  # changes whenever the file's text changes


def iter_notes(vault_path: str, exclude: list = None):
    """Yield every note in the vault, skipping hidden folders and excluded folders."""
    vault = Path(vault_path).expanduser()
    exclude = [e.strip().strip("/") for e in (exclude or []) if e.strip()]
    for path in sorted(vault.rglob("*.md")):
        rel = path.relative_to(vault).as_posix()
        folders = rel.split("/")[:-1]
        if any(part in SKIP_DIRS or part.startswith(".") for part in folders):
            continue
        if any(rel == e or rel.startswith(e + "/") for e in exclude):
            continue
        yield parse_note(path, vault)


def parse_note(path: Path, vault: Path) -> Note:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    meta, body = split_frontmatter(raw)
    title = path.stem
    return Note(
        path=path.relative_to(vault).as_posix(),
        title=title,
        body=clean_markdown(body),
        note_date=pick_date(meta, title, path),
        tags=collect_tags(meta, body),
        content_hash=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    )


def split_frontmatter(text: str):
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), text[match.end():]


def pick_date(meta: dict, title: str, path: Path) -> date:
    """Frontmatter date/created -> YYYY-MM-DD in the file name (daily notes) -> file modified time."""
    for key in ("date", "created", "created_at"):
        value = meta.get(key)
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            found = DATE_IN_NAME_RE.search(value)
            if found:
                try:
                    return date.fromisoformat(found.group(1))
                except ValueError:
                    pass
    found = DATE_IN_NAME_RE.search(title)
    if found:
        try:
            return date.fromisoformat(found.group(1))
        except ValueError:
            pass
    return datetime.fromtimestamp(path.stat().st_mtime).date()


def collect_tags(meta: dict, body: str) -> list:
    raw = meta.get("tags") or meta.get("tag") or []
    if isinstance(raw, str):
        raw = re.split(r"[,\s]+", raw)
    tags = {str(t).lstrip("#") for t in raw if t}
    tags.update(INLINE_TAG_RE.findall(strip_code(body)))
    return sorted(tags)


def strip_code(text: str) -> str:
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL)


def clean_markdown(text: str) -> str:
    """Turn Obsidian syntax into plain readable text for embedding."""
    text = OBSIDIAN_COMMENT_RE.sub("", text)

    def embed(match):
        target = match.group(1).split("|")[0]
        return "" if target.lower().endswith(IMAGE_EXTS) else f"(embedded note: {target})"

    def link(match):
        target, heading, alias = match.groups()
        return alias or (f"{target} > {heading}" if heading and target else target or heading or "")

    text = EMBED_RE.sub(embed, text)
    text = WIKILINK_RE.sub(link, text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split_sections(body: str) -> list:
    """Split markdown into (heading, text) pairs. Text before the first heading gets heading ''."""
    sections, heading, lines, in_code = [], "", [], False
    for line in body.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
        match = None if in_code else HEADING_RE.match(line)
        if match:
            if "\n".join(lines).strip():
                sections.append((heading, "\n".join(lines).strip()))
            heading, lines = match.group(2), []
        else:
            lines.append(line)
    if "\n".join(lines).strip():
        sections.append((heading, "\n".join(lines).strip()))
    return sections


def pack_paragraphs(text: str, max_chars: int) -> list:
    """Greedily group paragraphs into pieces of at most max_chars; hard-split giant paragraphs."""
    pieces, current = [], ""
    for para in [p.strip() for p in text.split("\n\n") if p.strip()]:
        while len(para) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(para[:max_chars])
            para = para[max_chars:]
        if current and len(current) + len(para) + 2 > max_chars:
            pieces.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        pieces.append(current)
    return pieces


def chunk_note(note: Note, max_chars: int = 1200) -> list:
    """Chunks keep their note title and heading so each one makes sense on its own."""
    chunks = []
    for heading, text in split_sections(note.body):
        label = f"{note.title} > {heading}" if heading else note.title
        for piece in pack_paragraphs(text, max_chars):
            chunks.append(f"[{label}]\n{piece}")
    if not chunks and note.title:
        chunks.append(f"[{note.title}]")  # empty note: still searchable by its title
    return chunks
