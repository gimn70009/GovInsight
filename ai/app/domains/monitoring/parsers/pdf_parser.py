import re
from collections import Counter
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.domains.monitoring.parsers.base import (
    AttachmentParseError,
    ParsedAttachment,
    page_texts_json,
)

MAX_PAGE_COUNT = 2_000


class PdfParseError(AttachmentParseError):
    pass


class PdfParser:
    def __init__(self, ocr=None):
        self.ocr = ocr

    def parse(self, file_path: Path) -> ParsedAttachment:
        warning = None
        try:
            reader = PdfReader(file_path, strict=False)
            if reader.is_encrypted:
                raise PdfParseError("암호화된 PDF 파일은 처리할 수 없습니다.")
            if len(reader.pages) > MAX_PAGE_COUNT:
                raise PdfParseError("PDF 페이지 수가 허용된 범위를 초과했습니다.")

            native = [self._extract_page_text(page) for page in reader.pages]
            pages = native.copy()
            if self.ocr is not None:
                pages, warning = self.ocr.enhance(reader, pages)
        except PdfParseError:
            raise
        except (PdfReadError, OSError, TypeError, ValueError) as exception:
            raise PdfParseError("PDF 파일을 읽을 수 없습니다.") from exception

        text = "\n\n".join(page for page in pages if page).strip()
        if not text:
            if warning:
                raise PdfParseError(warning + " PDF에서 읽을 텍스트가 없습니다.")
            raise PdfParseError("PDF 파일에서 텍스트를 찾지 못했습니다.")
        return ParsedAttachment(
            text=text, warning=warning,
            page_texts_json=page_texts_json(native, pages, converted=False),
        )

    def _extract_page_text(self, page: object) -> str:
        extract_text = getattr(page, "extract_text", None)
        if not callable(extract_text):
            return ""
        plain = _normalize_page_text(extract_text() or "")
        lines = plain.splitlines()
        # Layout is more expensive on long reference PDFs. Use it only when text
        # runs have collapsed into a dominant line or merged contact-table cells.
        collapsed = bool(lines and max(map(len, lines)) > max(120, len(plain) * 0.7))
        # A small contact table can be flattened even when the surrounding prose
        # keeps the longest line below the generic collapse threshold.
        merged_contacts = any(
            re.search(r"전화|이메일|문의처", line)
            and (len(re.findall(r"0\d{1,2}[- ]\d{3,4}[- ]\d{4}", line)) >= 2
                 or line.count("@") >= 2)
            for line in lines
        )
        submission_table = bool(
            re.search(r"제출\s*서류|서류명", plain)
            and len(re.findall(
                r"주요\s*내용|비고|필수|해당\s*시|파일\s*형식|제출\s*대상", plain,
            )) >= 2
            or bool(re.search(r"구\s*분\s*제출\s*서류", plain))
        )
        if collapsed or merged_contacts or submission_table:
            try:
                raw_layout = extract_text(extraction_mode="layout") or ""
                layout = _normalize_layout_text(raw_layout)
                # Layout can omit rotated text. Do not trade original conditions
                # or numbers for a prettier but incomplete page.
                unchanged = (
                    Counter(re.sub(r"\s+", "", layout)) == Counter(re.sub(r"\s+", "", plain))
                )
                if layout and unchanged:
                    return _submission_layout_tables(raw_layout)
            except (TypeError, ValueError, NotImplementedError):
                pass
        return plain





def _submission_layout_tables(value: str) -> str:
    """Recognize only an aligned two-column group/list table, using pypdf's text layout."""
    from app.domains.monitoring.parsers.table_text import Cell, render_table

    lines = value.splitlines()
    result = []
    index = 0
    header = re.compile(r"^\s*(구\s*분|제출\s*대상)\s{2,}(제출\s*서류|구비\s*서류)\s*$")
    group = re.compile(
        r"공통|필수|선택|해당시|.*(?:기관|기업|법인|개인|연구|과제)(?:만)?(?:제출|의경우)?",
    )
    bullet = re.compile(r"^(?:[-–—•▪◦●○]|[①-⑳]|\d{1,2}[.)])\s*")
    while index < len(lines):
        match = header.match(lines[index])
        if not match:
            result.append(_normalize_layout_text(lines[index]))
            index += 1
            continue
        column = match.start(2)
        cells = [Cell(0, 0, match[1]), Cell(0, 1, match[2])]
        target, paragraphs = "", []
        cursor = index + 1
        valid = True

        def flush():
            if target and paragraphs:
                row = len(cells) // 2
                cells.extend([Cell(row, 0, target), Cell(row, 1, "\n".join(paragraphs))])

        while cursor < min(len(lines), index + 100):
            line = lines[cursor]
            if not line.strip():
                cursor += 1
                continue
            if re.match(r"^\s*[□■]", line) or header.match(line):
                break
            left, right = line[:column].strip(), line[column:].strip()
            if left and group.fullmatch(re.sub(r"\s+", "", left)) and bullet.match(right):
                flush()
                target, paragraphs = left, [right]
            elif not left and right and target:
                if bullet.match(right) or right.startswith("※"):
                    paragraphs.append(right)
                else:
                    paragraphs[-1] += " " + right
            else:
                # Centred row labels, irregular columns and following prose are not guessed.
                valid = False
                break
            if sum(map(len, paragraphs)) > 8_000:
                valid = False
                break
            cursor += 1
        flush()
        table = render_table(cells) if valid and len(cells) > 2 else None
        if table:
            result.append(table)
            index = cursor
        else:
            result.append(_normalize_layout_text(lines[index]))
            index += 1
    return "\n".join(filter(None, result))


def _normalize_page_text(value: str) -> str:
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in value.splitlines()]
    return "\n".join(line for line in lines if line)



def _normalize_layout_text(value: str) -> str:
    # pypdf's existing layout pass supplies alignment spaces. Preserve them as
    # column separators; these are layout hints, not certified table cells.
    return "\n".join(
        re.sub(r"[ \t]{2,}", "\t", line.strip())
        for line in value.splitlines() if line.strip()
    )
