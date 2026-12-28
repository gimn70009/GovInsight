"""Read image-only notices using the existing Chromium and per-notice VLM budget."""

import asyncio
import base64
import threading
from pathlib import Path

from app.domains.monitoring.parsers.base import AttachmentParseError, ParsedAttachment
from app.domains.monitoring.parsers.vlm_ocr import VlmOcr

_MAX_BYTES = 10 * 1024 * 1024
_MAX_PART_BYTES = 2 * 1024 * 1024
_RENDER = threading.BoundedSemaphore(2)

# Read only the downloaded raster in an offline page. Re-encoding strips metadata.
# Pick a low-contrast row near each cut so Korean characters are not split in half.
_RENDER_PARTS = """async ({base64, count}) => {
    const img = new Image();
    const raw = Uint8Array.from(atob(base64), c => c.charCodeAt(0));
    img.src = URL.createObjectURL(new Blob([raw]));
    await img.decode();
    const w = img.naturalWidth, h = img.naturalHeight;
    if (Math.min(w,h) < 200 || Math.max(w,h) < 400 || w*h > 24000000 ||
        Math.max(w,h) > 24000) return [];
    const scale = Math.min(1, 1600/w, count*1600/h);
    const width = Math.round(w*scale), height = Math.round(h*scale);
    const parts = Math.min(count, Math.ceil(height/1600));
    const canvas = document.createElement('canvas');
    canvas.width = width;
    const ctx = canvas.getContext('2d', {willReadFrequently: true});
    function draw(start, end) {
        canvas.height = end-start;
        ctx.fillStyle = 'white';
        ctx.fillRect(0,0,width,canvas.height);
        ctx.drawImage(img,0,-start,width,height);
    }
    function cut(center) {
        const radius = 40;
        draw(center-radius,center+radius);
        const pixels = ctx.getImageData(0,0,width,canvas.height).data;
        let best = Infinity, line = center;
        for (let y=1; y<canvas.height-1; ++y) {
            let cost = Math.abs(y-radius);
            for (let x=1; x<width; ++x) {
                const i = 4*(y*width+x);
                cost += Math.abs(pixels[i+1]-pixels[i-3]);
                cost += Math.abs(pixels[i+1]-pixels[i+1-width*4]);
            }
            if (cost < best) { best=cost; line=center-radius+y; }
        }
        return line;
    }
    const result = [];
    let top = 0;
    for (let i=1; i<=parts; ++i) {
        const end = i===parts ? height : cut(Math.round(height*i/parts));
        draw(top,end);
        result.push(canvas.toDataURL('image/jpeg',0.93).split(',')[1]);
        top = end;
    }
    return result;
}"""


async def _render(data: bytes, count: int) -> list[bytes]:
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True, timeout=10000)
        try:
            async with asyncio.timeout(20):
                page = await browser.new_page(offline=True, service_workers="block")
                encoded = await page.evaluate(_RENDER_PARTS, {
                    "base64": base64.b64encode(data).decode("ascii"), "count": count,
                })
                return [base64.b64decode(part, validate=True) for part in encoded]
        finally:
            await browser.close()


def image_parts(path: Path, count: int) -> list[bytes]:
    if not 0 < path.stat().st_size <= _MAX_BYTES:
        raise AttachmentParseError("본문 이미지의 파일 크기를 확인해 주세요.")
    data = path.read_bytes()
    if not (data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a"))
            or data.startswith(b"RIFF") and data[8:12] == b"WEBP"):
        raise AttachmentParseError("지원하는 본문 이미지 형식이 아닙니다.")
    if not _RENDER.acquire(timeout=10):
        raise AttachmentParseError("본문 이미지 변환 처리 한도를 초과했습니다.")
    try:
        parts = asyncio.run(_render(data, count))
    except Exception as exc:
        raise AttachmentParseError("본문 이미지를 열 수 없습니다.") from exc
    finally:
        _RENDER.release()
    if not parts or any(not 0 < len(part) <= _MAX_PART_BYTES for part in parts):
        raise AttachmentParseError("본문 이미지의 해상도나 크기를 확인해 주세요.")
    return parts


class BodyImageParser:
    def __init__(self, ocr: VlmOcr):
        self.ocr = ocr

    def parse(self, file_path: Path) -> ParsedAttachment:
        settings = self.ocr.settings
        if not settings.enabled or not settings.api_key:
            raise AttachmentParseError("본문 이미지의 VLM OCR 설정을 확인해 주세요.")
        if self.ocr.files >= settings.max_files_per_document:
            raise AttachmentParseError("게시글의 이미지 판독 파일 한도에 도달했습니다.")
        limit = min(settings.max_pages_per_file, settings.max_calls_per_document)
        parts = image_parts(file_path, limit)
        pages = self.ocr.transcribe_image(parts)
        if not pages:
            raise AttachmentParseError("본문 이미지 판독이 불완전합니다. 원문을 확인해 주세요.")
        return ParsedAttachment(text="\n\n".join(pages))
