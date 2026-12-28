"""Optional, on-demand page recovery for an already downloaded attachment."""

import asyncio
import io
import logging
import re
import tempfile
import time
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path

from app.domains.monitoring.parsers.vlm_config import VlmOcrSettings

logger = logging.getLogger(__name__)

# Only the collection process can supply bytes. Never accept paths or URLs from an API client.
_ORIGINALS: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
_BYTE_LIMIT = 64 * 1024 * 1024
_LIFETIME = 3600
_SLOTS = asyncio.Semaphore(2)
_FORM = re.compile(r"사업\s*계획서|연구\s*개발\s*계획서|제안서|신청서|실증\s*계획서|작성\s*요령")
_FIELD = re.compile(
    r"추진\s*(일정|계획|배경)|기대\s*효과|실증\s*목표|사업\s*목표|구체적으로\s*작성"
)


def _expire(key, deadline):
    if key in _ORIGINALS and _ORIGINALS[key][0] == deadline:
        _ORIGINALS.pop(key)


async def remember_source(path: Path, name: str, key: str, size: int):
    if Path(name).suffix.lower() not in {".pdf", ".hwp", ".hwpx"} or not 0 < size <= 20 * 1024**2:
        return
    try:
        data = await asyncio.to_thread(path.read_bytes)
    except OSError:
        return
    deadline = time.monotonic() + _LIFETIME
    _ORIGINALS[key] = (deadline, data)
    _ORIGINALS.move_to_end(key)
    while len(_ORIGINALS) > 128 or sum(len(v[1]) for v in _ORIGINALS.values()) > _BYTE_LIMIT:
        _ORIGINALS.popitem(last=False)
    asyncio.get_running_loop().call_later(_LIFETIME, _expire, key, deadline)


def form_pages(pages, generic):
    ranked = []
    for i, page in enumerate(pages):
        score = 3 * len(_FIELD.findall(page)) + len(_FORM.findall(page))
        if score:
            ranked.append((score, i))
    ordered = [i for _, i in sorted(ranked, reverse=True)]
    following = [i + 1 for i in ordered if i + 1 < len(pages)]
    return list(dict.fromkeys([*ordered, *generic, *following]))


def _read(data, name, key, settings):
    from pypdf import PdfReader

    from app.domains.monitoring.parsers.hwp_pdf_converter import HwpPdfConverter
    from app.domains.monitoring.parsers.pdf_parser import PdfParser
    from app.domains.monitoring.parsers.vlm_ocr import VlmOcr

    if data.startswith(b"%PDF"):
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted or len(reader.pages) > 100:
            return ""
        parser = PdfParser()
        pages = [parser._extract_page_text(page) for page in reader.pages]
    elif Path(name).suffix.lower() in {".hwp", ".hwpx"}:
        with tempfile.TemporaryDirectory(prefix="govinsight-form-") as directory:
            source = Path(directory) / "form"
            source.write_bytes(data)
            converted = HwpPdfConverter().convert(source)
        reader = PdfReader(io.BytesIO(converted.pdf))
        pages = converted.page_texts
    else:
        return ""
    ocr = VlmOcr(settings, document_key=key[:12])
    enhanced, _ = ocr.enhance(reader, pages, page_selector=form_pages)
    return "\n\n".join(
        f"[추가 시각 판독 {i + 1}쪽]\n{page}" for i, page in enumerate(enhanced)
        if page.strip() and page != pages[i]
    )


async def supplement_for_form(request, limit):
    key = getattr(request, "file_hash", "")
    original = _ORIGINALS.get(key)
    if not original or original[0] <= time.monotonic():
        return ""
    text = request.template_text
    if not request.force_refresh and (
        len(text) >= 150 and not (_FORM.search(text) or _FORM.search(request.file_name))
        or "[PDF " in text or "구체적으로 작성" in text and "[표]" in text
    ):
        return ""
    try:
        settings = VlmOcrSettings.from_env()
        if not settings.enabled or not settings.api_key:
            return ""
        settings = replace(settings, max_pages_per_file=min(settings.max_pages_per_file, 2),
                           timeout_seconds=min(settings.timeout_seconds, 35),
                           page_timeout_seconds=min(settings.page_timeout_seconds, 30))
        async with asyncio.timeout(60), _SLOTS:
            extra = await asyncio.to_thread(_read, original[1], request.file_name, key, settings)
        return extra if len(extra) + len(text) + 2 <= limit else ""
    except Exception as exc:
        logger.info("제안서 추가 판독 생략 reason=%s", type(exc).__name__)
        return ""
