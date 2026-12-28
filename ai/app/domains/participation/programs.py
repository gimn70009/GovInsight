"""Ground each program in the supplied notice before resolving condition references."""

import json
import re
from collections import Counter

from pydantic import Field

from . import citations, context_labels
from .schemas import StrictModel


class Program(StrictModel):
    source_id: str
    name: str = Field(max_length=100)
    parent_id: str | None


def outlines(selected, contexts):
    """Keep whole lines, tied to the selected sources of the same original document."""
    ids = {source.id for source in selected}
    result = {}
    remaining = 3200
    for block in contexts:
        linked = list(dict.fromkeys(s for s in block.source_ids if s in ids))
        if not linked:
            continue
        lines = []
        for line in block.lines:
            size = len(json.dumps(line, ensure_ascii=False).encode()) + 1
            if size > remaining:
                continue
            lines.append(line)
            remaining -= size
        if lines:
            result[f"H{len(result) + 1}"] = {"source_ids": linked, "lines": lines}
    return result


def _name(value):
    compact = re.sub(r"\s+", "", value)
    return bool(compact and not (
        context_labels.structural_label(value) or context_labels.program_role(value)
        or re.fullmatch(
            r"(?:지원|모집|공모)?(?:세부|내역)?(?:사업|과제)?(?:지원)?(?:유형|구분|종류|분류|명)"
            r"|공통|전체|일괄|신청기업|중소기업|중견기업|대기업|소상공인|기관|단체|기업|지원|트랙",
            compact,
        )
        or re.search(r"하여|하며|하도록|하는경우|에따라|중선택|중택|할수있|합니다|됩니다|해야함",
                     compact)
        or re.search(r"[\n\t]| / | · ", value)
    ))


def _mentions(name, text):
    # A short name cannot be a fragment of another type, e.g. Track 1 vs Track 10.
    return re.search(
        r"(?<!\w)" + re.escape(name) + r"(?=$|[^\w]|(?:은|는|의|에|만|과|와|별)(?!\w))",
        text,
    )


def _table_context(source, reference):
    """Use only the cited row key and its column heading for a cell reference."""
    match = citations.REFERENCE.fullmatch(reference)
    if not match or not match[3]:
        return ""
    lines = source.excerpt.splitlines()
    row, col = int(match[1]) - 1, int(match[3]) - 1
    if not 0 <= row < len(lines):
        return ""
    start = row
    while start > 0 and "\t" in lines[start - 1]:
        start -= 1
    header = lines[start].split("\t")
    return lines[row].split("\t")[0] + "\n" + (header[col] if col < len(header) else "")


class Catalog:
    def __init__(self, programs, sources, contexts):
        self.paths = {}
        self.documents = {}
        self.invalid_sources = set()
        origins = {sid: {sid} if contexts else set(sources) for sid in sources}
        evidence = {sid: source.excerpt + "\n" + source.group_label
                    for sid, source in sources.items()}
        for ref, block in contexts.items():
            ids = set(block["source_ids"])
            evidence[ref] = "\n".join(block["lines"])
            origins[ref] = ids
            for sid in ids:
                origins[sid] = ids
        for i, program in enumerate(programs, 1):
            key = f"P{i}"
            name = program.name.strip()
            parent = program.parent_id
            doc = origins.get(program.source_id, set())
            ancestors = self.paths.get(parent, ())
            path = (*ancestors, name)
            if (not _name(name) or not _mentions(name, evidence.get(program.source_id, ""))
                    or (parent is not None and not doc.intersection(self.documents.get(parent, ())))
                    or name in ancestors or path in self.paths.values()
                    or len(" · ".join(path)) > 100):
                self.invalid_sources.update(doc or sources)
                continue
            self.paths[key] = path
            self.documents[key] = doc

    def resolve(self, value, source, quote, context, reference):
        if not value:
            return None
        paths = {k: p for k, p in self.paths.items() if source.id in self.documents[k]}
        # A single program (including a chain with just one leaf) needs no label.
        siblings = Counter(p[:-1] for p in self.paths.values())
        if not paths or not any(n > 1 for n in siblings.values()):
            return None
        local = "\n".join([quote, _table_context(source, reference),
                           *[context.get(k, "") for k in ("section", "parent", "program")]])
        cited = {p for p in paths.values() if _mentions(p[-1], local)}
        if value == "공통":
            # Never generalize an incomplete catalog or a document-local branch.
            leaves = {p for p in self.paths.values() if p not in siblings}
            if source.id in self.invalid_sources or len(paths) != len(self.paths):
                return None
            return "공통" if not cited or leaves <= cited else None
        keys = list(dict.fromkeys(re.split(r"\s*[,/]\s*", value.strip())))
        if not all(k in paths for k in keys):
            return None
        for key in keys:
            path = paths[key]
            if path not in cited:
                return None
            # Homonymous tracks require evidence of their parent as well.
            for other in paths.values():
                if other == path:
                    continue
                if other[-1] == path[-1] and not any(
                    _mentions(parent, local) for parent in path[:-1] if parent not in other[:-1]
                ):
                    return None
                if other in cited and other[:-1] == path[:-1] and other not in (
                    paths[k] for k in keys
                ):
                    return None
        label = " / ".join(" · ".join(paths[k]) for k in keys)
        return label if len(label) <= 100 else None
