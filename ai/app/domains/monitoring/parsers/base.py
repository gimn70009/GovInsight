import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class ParsedAttachment:
    text: str
    archive_entries: tuple[dict, ...] = ()
    warning: str | None = None
    page_texts_json: str | None = None
    page_index_attempted: bool = False


def page_texts_json(native: list[str], readings: list[str], *, converted: bool) -> str | None:
    """Keep empty page slots and separate native/OCR variants, never truncate an index."""
    if not native or len(native) != len(readings):
        return None
    pages = []
    size = 0
    for text, reading in zip(native, readings, strict=True):
        variants = [text]
        if reading.strip() and reading != text:
            variants.append(reading)
        size += sum(map(len, variants))
        if size > 2_000_000:
            return None
        pages.append(variants)
    data = json.dumps({"converted": converted, "pages": pages}, ensure_ascii=False)
    # Java validates the callback length in UTF-16 code units.
    return data if len(data.encode("utf-16-le", errors="replace")) <= 4_000_000 else None


class AttachmentParseError(Exception):
    pass


class AttachmentTextParser(Protocol):
    def parse(self, file_path: Path) -> ParsedAttachment: ...
