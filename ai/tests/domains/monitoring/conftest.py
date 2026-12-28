import zipfile

import pytest

from app.domains.monitoring.parsers.hwpx_parser import HwpxParser


@pytest.fixture(autouse=True)
def disable_paid_ocr(monkeypatch):
    # A developer's real .env must never turn parser tests into paid API calls.
    monkeypatch.setenv("VLM_OCR_ENABLED", "false")


@pytest.fixture
def parse_hwpx_section(tmp_path):
    """Exercise the same package checks and XML reader used for downloaded attachments."""
    def parse(xml: str | bytes) -> str:
        path = tmp_path / "section.hwpx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("Contents/section0.xml", xml)
        return HwpxParser().parse(path).text

    return parse
