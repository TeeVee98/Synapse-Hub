# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98)
# SPDX-License-Identifier: MIT
"""Small offline Windows tasks. Parse whole requests, never execute a partial match."""
import re
from typing import Any, Mapping, Optional, Sequence

from tools.computer_use.grounding.ax_matcher import fold_diacritics


def office_or_calculator(raw: str) -> tuple[str, str] | None:
    folded = fold_diacritics(raw)
    calc = re.fullmatch(
        r"(?:mo|open) (?:calculator|may tinh|calc)(?:,| roi| va| and| then) "
        r"(?:tinh|calculate|compute) ([0-9]{1,7}(?:\.[0-9]{1,4})? *[+\-*/] *[0-9]{1,7}(?:\.[0-9]{1,4})?)[.!]?", folded)
    if calc:
        return "calc.exe", "calculate:" + calc[1].replace(" ", "")
    sheet = re.fullmatch(
        r"(?:mo|open) libre ?office(?: calc)?(?:,| roi| va| and| then) "
        r"(?:tao|create) (?:(?:mot|1|a) )?(?:(?:file|tep|bang|bang tinh) )?"
        r"(?:excel mau|mau|sample spreadsheet|sample excel file|sample workbook)"
        r"(?: (?:va nhap|and type) (.{1,100}?) (?:vao o|in) a1)?"
        r"(,? (?:khong luu|do not save))?(?: di)?[.!]?", folded)
    if not sheet:
        return None
    header = "Product"
    if sheet[1]:
        words = raw.split()
        start = len(folded[:sheet.start(1)].split())
        header = " ".join(words[start:start + len(sheet[1].split())]).strip('"')
    request = folded[:sheet.start(1)] if sheet[1] else folded
    save = not sheet[2] and any(word in request.split() for word in ("file", "tep"))
    return "scalc.exe", ("sample-file:" if save else "sample:") + header


_SHAPES = {
    "house": "house", "nha": "house", "can nha": "house", "ngoi nha": "house",
    "tron": "circle", "circle": "circle", "vuong": "square", "square": "square",
    "tam giac": "triangle", "triangle": "triangle", "star": "star", "ngoi sao": "star",
}
_DRAW = re.compile(
    r"(?:(?:hay |please )?(?:mo|open|launch|start) (?:microsoft |ms ?)?paint"
    r"(?:,? (?:roi |va |sau do |and |then )?)|(?:trong|in) paint,? )"
    r"(?:ve|draw) (?:(?:1|mot|a|an) )?(?:simple )?(?:hinh )?"
    r"([a-z ]+?)(?: don gian)?(?: di| nhe| please)?[.!]?"
)


def drawing(raw: str) -> str:
    match = _DRAW.fullmatch(fold_diacritics(raw))
    return _SHAPES.get(match[1], "") if match else ""


def match_control(elements: Sequence[Any], target: Any) -> Optional[str]:
    """Select an exact, unique, enabled control. Never use fuzzy text to commit input."""
    if not isinstance(target, str) or not target.strip():
        return None
    label = fold_diacritics(target)
    matches = [item.get("ref") for item in elements if isinstance(item, dict) and not item.get("sensitive")
               and item.get("enabled", True) is True and item.get("ref")
               and (item["ref"] == target or fold_diacritics(item.get("label") or "") == label)]
    return str(matches[0]) if len(matches) == 1 else None


def ui_request(raw: str, catalog: Mapping[str, tuple[str, str]]) -> list[tuple[str, str, str]]:
    """Resolve explicit Windows commands. Labels are matched against fresh UIA observations at runtime."""
    raw = " ".join(raw.split())
    head = re.match(r"^(?:mo|open|launch|start|trong|in) (.+?)(?:,? (?:roi |va |and |then )?)"
                    r"(?=bam |nhan |click |select |chon |inspect controls|quan sat|liet ke nut|scroll |cuon )",
                    fold_diacritics(raw))
    if not head or head[1].strip(",") not in catalog:
        return []
    exe = catalog[head[1].strip(",")][1]
    tail = raw.split(" ", head[0].count(" "))[-1]
    result = [("focus_app" if head[0].startswith(("trong ", "in ")) else "open_app", exe, "")]
    parts = re.split(r" +(?:rồi|roi|then|and|và|va) +(?=bấm |bam |nhấn |nhan |click |select |chọn |chon |cuộn |scroll )",
                     tail, flags=re.IGNORECASE)
    if len(parts) > 6:
        return []
    for part in parts:
        folded = fold_diacritics(part)
        if folded in ("inspect controls", "quan sat", "liet ke nut"):
            result.append(("observe", "window", ""))
        elif folded in ("scroll down", "scroll up", "cuon len", "cuon xuong"):
            result.append(("scroll", "up" if folded.endswith(("up", "len")) else "down", ""))
        elif re.fullmatch(r"(?:bam|nhan|click|select|chon) .{1,100}", folded):
            target = part.split(" ", 1)[1].strip(" '\"")
            if not target:
                return []
            result.append(("click", target, ""))
        else:
            return []
    return result
