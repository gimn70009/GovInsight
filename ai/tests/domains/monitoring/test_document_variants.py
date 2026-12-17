import asyncio
import json
from unittest.mock import Mock

import httpx
import pytest

from app.domains.monitoring.downloaders import AttachmentDownloader, document_variants
from app.domains.monitoring.downloaders.document_variants import DocumentVariants
from app.domains.monitoring.parsers.base import AttachmentParseError, ParsedAttachment
from app.domains.monitoring.parsers.hwp_pdf_converter import ConvertedHwp, HwpPdfConverter
from app.domains.monitoring.schemas.collected_document import (
    CollectedAttachment,
    CollectedDocument,
    SourceCollectionResult,
)


def test_label_does_not_override_pdf_signature_or_markdown_disposition():
    def respond(request):
        if request.url.path == "/pdf":
            return httpx.Response(200, content=b"%PDF-1.4\n")
        return httpx.Response(
            200, content=b"# Text", headers={"content-disposition": 'attachment;filename="x.md";'}
        )

    registry = Mock()
    registry.find.side_effect = lambda name: registry.parser if name == "안내.pdf" else None
    registry.parser.parse.return_value = ParsedAttachment("PDF text")
    downloader = AttachmentDownloader(
        transport=httpx.MockTransport(respond), parser_registry=registry
    )
    doc = CollectedDocument(
        title="공고", original_url="https://example.org/", attachments=[
            CollectedAttachment(file_name="안내.hwpx", download_url="https://example.org/" + path)
            for path in ["pdf", "md"]
        ],
    )
    results = asyncio.run(downloader.enrich_results([
        SourceCollectionResult(source_id=1, documents=[doc])
    ]))
    pdf, markdown = results[0].documents[0].attachments
    assert pdf.file_name == "안내.pdf" and pdf.extracted_text == "PDF text"
    assert markdown.file_name == "안내.md" and markdown.parse_status == "UNSUPPORTED"
    assert pdf.download_url == doc.attachments[0].download_url
    assert pdf.file_hash != markdown.file_hash


@pytest.mark.parametrize("first,second", [("pdf", "hwpx"), ("hwp", "pdf")])
def test_suppress_duplicate_ocr_only_for_similar_content(monkeypatch, tmp_path, first, second):
    text = " ".join(f"공고 내용 {i}" for i in range(120))
    parser = Mock()
    parser.parse.return_value = ParsedAttachment(text, page_texts_json="original")
    variants = DocumentVariants()
    variants.parse(tmp_path, "안내." + first, parser)
    local = ParsedAttachment(text + " 끝", page_texts_json="own pages")
    probe = Mock(return_value=local)
    monkeypatch.setattr(document_variants, "_local", probe)
    assert variants.parse(tmp_path, "안내." + second, parser) is local
    assert parser.parse.call_count == 1
    probe.return_value = ParsedAttachment("다른 내용")
    variants.parse(tmp_path, "안내." + second, parser)
    probe.side_effect = AttachmentParseError("image only")
    variants.parse(tmp_path, "안내." + second, parser)
    DocumentVariants().parse(tmp_path, "안내." + second, parser)
    assert probe.call_count == 3 and parser.parse.call_count == 4


def test_budget_exhaustion_keeps_local_page_index_and_original_text(monkeypatch, tmp_path):
    converter = Mock(return_value=ConvertedHwp(b"", ["", "제출서류 표"]))
    monkeypatch.setattr(HwpPdfConverter, "convert", converter)
    parser = Mock()
    parser.parse.return_value = ParsedAttachment("제출 서류 원문", warning="OCR 한도")
    variants = DocumentVariants()
    result = variants.parse(tmp_path, "공고.hwpx", parser)
    assert json.loads(result.page_texts_json) == {
        "converted": True, "pages": [[""], ["제출서류 표"]]
    }
    assert result.text == "제출 서류 원문" and result.warning == "OCR 한도"
    converter.side_effect = TimeoutError()
    for index in range(3):
        assert variants.parse(tmp_path, f"{index}.hwpx", parser) == parser.parse.return_value
    assert converter.call_count == 2
    parser.parse.return_value = ParsedAttachment("신청자격", page_index_attempted=True)
    DocumentVariants().parse(tmp_path, "안내.hwp", parser)
    assert converter.call_count == 2
