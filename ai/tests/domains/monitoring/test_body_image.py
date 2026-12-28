import asyncio
import json
import struct
import zlib
from unittest.mock import patch

import httpx
import pytest

from app.domains.monitoring.downloaders import AttachmentDownloader
from app.domains.monitoring.parsers import body_image, vlm_ocr
from app.domains.monitoring.parsers.base import AttachmentParseError
from app.domains.monitoring.parsers.body_image import BodyImageParser, image_parts
from app.domains.monitoring.parsers.pdf_parser import PdfParser
from app.domains.monitoring.parsers.registry import AttachmentParserRegistry
from app.domains.monitoring.schemas.collected_document import (
    CollectedAttachment,
    CollectedDocument,
    SourceCollectionResult,
)
from app.domains.monitoring.schemas.collection_result import CollectionSourceResultRequest
from tests.domains.monitoring.test_vlm_ocr import ocr, response, scan_pdf


@pytest.fixture(autouse=True)
def clear_cache():
    vlm_ocr._CACHE.clear()
    yield
    vlm_ocr._CACHE.clear()


def png(width, height):
    # Synthetic grayscale bands with the same dimensions as a long notice.
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    rows = b"".join(b"\x00" + bytes([50 + (row * 3 // height) * 70]) * width
                    for row in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                                               8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def poster():
    return CollectedAttachment(file_name="본문 이미지 1.png",
                               download_url="https://example.org/image.png", is_body_image=True)


def enrich(service, files, download, text=None):
    doc = CollectedDocument(original_url="https://example.org/notice", title="결과 발표",
                            content_text=text, attachments=files)
    downloader = AttachmentDownloader(transport=httpx.MockTransport(download))
    with patch.object(downloader.parser_registry._pdf_parser, "get_parser",
                      return_value=PdfParser(ocr=service)):
        result = asyncio.run(downloader.enrich_results([
            SourceCollectionResult(source_id=1, documents=[doc])
        ]))
    return CollectionSourceResultRequest.from_collected(result[0]).model_dump(by_alias=True)[
        "documents"
    ][0]["attachments"]


def test_long_poster_is_split_cached_and_sent_in_original_order_without_real_api():
    calls = []

    async def read(request):
        payload = json.loads(request.content)
        item = payload["input"][0]["content"][0]
        assert item["type"] == "input_image" and item["detail"] == "high"
        assert item["image_url"].startswith("data:image/jpeg;base64,")
        assert payload["store"] is False
        assert "마스킹" in payload["instructions"]
        calls.append(item["image_url"])
        index = len(calls)
        if index == 1:
            await asyncio.sleep(.05)
        return response({"complete": True, "blocks": [
            {"kind": "text", "text": f"판독문 {index}", "cells": []},
        ]})

    data = png(800, 4550)
    service = ocr(read)
    for _ in range(2):
        files = enrich(service, [poster()], lambda _: httpx.Response(200, content=data))
        assert files[0]["parseStatus"] == "COMPLETED"
        assert files[0]["extractedText"] == "판독문 1\n\n판독문 2\n\n판독문 3"
        assert "isBodyImage" not in files[0]
    assert len(set(calls)) == len(calls) == service.calls == 3


def test_existing_text_and_unmarked_pictures_do_not_start_ocr():
    def unexpected(_):
        pytest.fail("unexpected request")

    assert enrich(ocr(unexpected), [poster()], unexpected, text="기존 본문") == []
    ordinary = poster().model_copy(update={"is_body_image": False})
    files = enrich(ocr(unexpected), [ordinary], lambda _: httpx.Response(200, content=b"test"))
    assert files[0]["parseStatus"] == "UNSUPPORTED"
    assert AttachmentParserRegistry().find("logo.png") is None


def test_a_readable_attachment_skips_body_image():
    pdf = CollectedAttachment(file_name="공고.pdf", download_url="https://example.org/file.pdf")

    def download(request):
        assert request.url.path == "/file.pdf"
        return httpx.Response(200, content=scan_pdf())

    files = enrich(ocr(lambda _: response()), [poster(), pdf], download)
    assert len(files) == 1 and files[0]["fileName"] == "공고.pdf"
    assert files[0]["parseStatus"] == "COMPLETED"


@pytest.mark.parametrize("failure", ["incomplete", "limit"])
def test_partial_image_is_not_mistaken_for_a_complete_source(monkeypatch, failure):
    def read(request):
        if failure == "incomplete" and b"c2Vjb25k" in request.content:
            return response({"complete": False, "blocks": []})
        return response()

    monkeypatch.setattr(body_image, "image_parts", lambda *_: [b"first", b"second"])
    service = ocr(read, max_calls_per_document=2)
    if failure == "limit":
        service.calls = 1
    files = enrich(service, [poster()], lambda _: httpx.Response(200, content=b"test"))
    assert service.calls == 2
    assert files[0]["parseStatus"] == "FAILED"
    assert files[0]["extractedText"] is None
    assert "이미지" in files[0]["errorMessage"]


def test_file_limit_and_disabled_ocr_do_not_render(tmp_path):
    service = ocr(lambda _: pytest.fail(), max_files_per_document=1)
    service.files = 1
    for config in [service, ocr(lambda _: pytest.fail(), enabled=False)]:
        with pytest.raises(AttachmentParseError):
            BodyImageParser(config).parse(tmp_path / "not_downloaded")


def test_small_or_invalid_file_never_reaches_model(tmp_path):
    path = tmp_path / "source"
    for data in [b"<svg></svg>", b"\xff\xd8\xffinvalid", png(100, 100)]:
        path.write_bytes(data)
        with pytest.raises(AttachmentParseError):
            image_parts(path, 4)
