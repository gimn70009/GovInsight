"""Keep page indexes per physical download, even when a portal reuses a link label."""

import logging
import re
import unicodedata
from dataclasses import replace
from pathlib import Path

from app.domains.monitoring.file_names import (
    attachment_file_extension,
    normalize_attachment_file_name,
)
from app.domains.monitoring.parsers.base import (
    AttachmentParseError,
    AttachmentTextParser,
    ParsedAttachment,
    page_texts_json,
)
from app.domains.monitoring.parsers.detected_parser import detect_document_extension

logger = logging.getLogger(__name__)
_HWP = {".hwp", ".hwpx"}
_EVIDENCE = re.compile(r"(제출|구비|신청)\s*(서류|자료)|(?:신청|지원|참여)\s*(자격|대상|요건)")


def actual_name(path: Path, name: str, disposition: str) -> str:
    declared = attachment_file_extension(name)
    if declared not in _HWP | {".pdf", ".docx", ".xlsx"}:
        return name
    extension = detect_document_extension(path, "")
    if not extension and re.search(r"""(?i)filename\*?=[^;]+\.md["']?\s*(?:;|$)""", disposition):
        with path.open("rb") as stream:
            sample = stream.read(4096)
        if sample and b"\0" not in sample and not sample.lstrip().startswith(b"<"):
            try:
                sample.decode("utf-8")
            except UnicodeDecodeError as error:
                if error.reason != "unexpected end of data":
                    return name
            extension = ".md"
    if not extension or extension == declared:
        return name
    # Never take a path or basename from Content-Disposition.
    stem = normalize_attachment_file_name(name)[:-len(declared)]
    return stem[:500 - len(extension)] + extension


def _shingles(text: str) -> set[str]:
    body = text.partition("[문서 전체 텍스트 추출]\n")[2] or text
    compact = re.sub("[^가-힣a-z0-9]", "", unicodedata.normalize("NFKC", body).lower())
    if len(compact) > 50000:
        compact = compact[:25000] + compact[-25000:]
    return {compact[i:i + 5] for i in range(len(compact) - 4)}


def _same_content(first: str, second: str) -> bool:
    # This only suppresses redundant paid OCR. Never copy text, pages or links.
    a, b = _shingles(first), _shingles(second)
    return min(len(a), len(b)) >= 100 and len(a & b) >= 0.75 * max(len(a), len(b))


def _local(path: Path, extension: str) -> ParsedAttachment:
    if extension == ".pdf":
        from app.domains.monitoring.parsers.pdf_parser import PdfParser

        return PdfParser().parse(path)
    if extension == ".hwpx":
        from app.domains.monitoring.parsers.hwpx_parser import HwpxParser

        return HwpxParser().parse(path)
    from app.domains.monitoring.parsers.hwp_parser import HwpParser

    return HwpParser().parse(path)


class DocumentVariants:
    """One notice, excluding ZIP entries and inline images."""

    def __init__(self) -> None:
        self._texts: dict[tuple[str, bool], str] = {}
        self._local_pages_left = 2

    def parse(self, path: Path, name: str, parser: AttachmentTextParser) -> ParsedAttachment:
        extension = attachment_file_extension(name)
        if extension not in _HWP | {".pdf"}:
            return parser.parse(path)
        stem = normalize_attachment_file_name(name)[:-len(extension)]
        is_pdf = extension == ".pdf"
        other = self._texts.get((stem, not is_pdf))
        parsed = None
        if other:
            try:
                local = _local(path, extension)
                if _same_content(other, local.text):
                    parsed = local
            except (ImportError, OSError, AttachmentParseError):
                # Image-only PDFs can still benefit from the normal OCR path.
                pass
        if parsed is None:
            parsed = parser.parse(path)
        if parsed.text:
            self._texts[stem, is_pdf] = parsed.text
        if (not is_pdf and not parsed.page_texts_json and not parsed.page_index_attempted
                and self._local_pages_left and _EVIDENCE.search(parsed.text)):
            self._local_pages_left -= 1
            try:
                from app.domains.monitoring.parsers.hwp_pdf_converter import HwpPdfConverter

                pages = HwpPdfConverter().convert(path).page_texts
                index = page_texts_json(pages, pages, converted=True)
                return replace(parsed, page_texts_json=index)
            except Exception as exc:
                logger.warning("Local page indexing unavailable: %s", type(exc).__name__)
        return parsed
