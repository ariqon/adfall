"""Lossless character pagination and conservative AD judgment section lookup."""

import re
from typing import Any


_JUDGMENT = re.compile(r"^ARBETSDOMSTOLEN (?:DOM )?Dom (?:nr )?\d+/\d{2}\b", re.M)
_PANEL = re.compile(r"^Ledamöter:", re.M)
_HEADING = re.compile(r"^(Domskäl|Domslut)[ \t]*\r?$", re.M)
_OTHER_DOCUMENT = re.compile(
    r"^(?:ARBETSDOMSTOLEN BESLUT\b|(?:[A-ZÅÄÖ -]+ )?TINGSRÄTT\b|"
    r"(?:Bilaga|BILAGA)[ \t]*\r?$|Skiljaktig mening[ \t]*\r?$)",
    re.M,
)


# New exports have a multi-line header, and may include a cover page.
_MODERN = re.compile(
    r"\AARBETSDOMSTOLEN\s+(?:DOM\s+)?(?:2026-\d\d-\d\d\s+)?"
    r"AD 2026 nr (\d+)\s+(?:2026-\d\d-\d\d\s+)?Mål nr\b"
)
_MODERN_PANEL = re.compile(r"^Ledam(?:ot|öter):", re.M)
_DECISION = re.compile(
    r"^(SKÄL|SKÄL FÖR BESLUTET|Skäl för beslutet|Slut|ARBETSDOMSTOLENS STÄLLNINGSTAGANDE)$",
    re.M,
)
_MODERN_JUDGMENT = re.compile(r"^(Domskäl|DOMSKÄL|Domslut|DOMSLUT)$", re.M)


def _modern_bounds(text: str, section: str, number: str) -> tuple[int, int, str] | None:
    panel = _MODERN_PANEL.search(text)
    if not panel or _OTHER_DOCUMENT.search(text, 0, panel.start()):
        return None
    header = text[:min(5500, panel.start())]
    kind = re.search(r"ARBETSDOMSTOLEN\s+(BESLUT|TREDSKODOM)\s+AD 2026 nr (\d+)\b", header)
    if kind and kind[2] != number:
        return None
    label = kind[1].capitalize() if kind else "Dom"
    decision = label == "Beslut"
    pattern = _DECISION if decision else _MODERN_JUDGMENT
    headings = list(pattern.finditer(text, 0, panel.start()))
    if len(headings) != 2:
        return None
    reasons, ruling = headings
    if decision:
        if reasons[1].lower() not in {"skäl", "skäl för beslutet"} or ruling[1] not in {
            "Slut", "ARBETSDOMSTOLENS STÄLLNINGSTAGANDE"
        }:
            return None
    elif (reasons[1].lower(), ruling[1].lower()) != ("domskäl", "domslut"):
        return None
    if not text[reasons.end():ruling.start()].strip() or not text[ruling.end():panel.start()].strip():
        return None
    if section == "domskäl":
        return reasons.start(), ruling.start(), label
    return ruling.start(), panel.start(), label


def _judgment_bounds(text: str, section: str) -> tuple[int, int] | None:
    # Appended district court judgments can themselves contain both headings.
    # Never look past the AD panel, or infer the outcome from the parties' requests.
    panel = _PANEL.search(text)
    if not panel or _OTHER_DOCUMENT.search(text, 0, panel.start()):
        return None
    headings = list(_HEADING.finditer(text, 0, panel.start()))
    if [m[1] for m in headings] != ["Domskäl", "Domslut"]:
        return None
    reasons, ruling = headings
    if not _JUDGMENT.search(text, 0, reasons.start()):
        return None
    if not text[reasons.end():ruling.start()].strip() or not text[ruling.end():panel.start()].strip():
        return None
    if section == "domskäl":
        return reasons.start(), ruling.start()
    return ruling.start(), panel.start()


def read_case_text(
    text: str | None,
    section: str = "fulltext",
    offset: int = 0,
    chars: int = 6000,
) -> dict[str, Any]:
    """Offsets count Unicode code points in the selected section, including its heading."""
    section = section.strip().lower()
    if section == "domskal":
        section = "domskäl"
    result = {
        "section": section, "offset": offset, "section_start": None,
        "total_chars": 0, "next_offset": None, "has_more": False, "fulltext": None,
    }
    if section not in {"domskäl", "domslut", "fulltext"}:
        return {**result, "error": "Välj fulltext, domskäl eller domslut."}
    if not text:
        return {**result, "error": "Fulltext saknas i databasen. Kontrollera originalkällan."}
    if section == "fulltext":
        start, end = 0, len(text)
    else:
        if modern := _MODERN.match(text):
            segment = _modern_bounds(text, section, modern[1])
            bounds = segment[:2] if segment else None
            if segment:
                result["document_type"] = segment[2]
                result["original_heading"] = text[segment[0]:text.index("\n", segment[0])]
        else:
            bounds = _judgment_bounds(text, section)
        if bounds is None:
            return {**result, "error": (
                "Kan inte säkert avgränsa avsnittet i Arbetsdomstolens dom. "
                "Läs fulltext eller kontrollera originalkällan."
            )}
        start, end = bounds

    size = end - start
    result.update(section_start=start, total_chars=size)
    if not 0 <= offset < size:
        return {**result, "error": f"offset måste ligga mellan 0 och {size - 1}."}
    if chars < 1:
        return {**result, "error": "Antalet tecken måste vara positivt."}
    stop = min(offset + min(chars, 50_000), size)
    # No trimming, normalization or truncation markers. Pages concatenate exactly.
    return {
        **result,
        "fulltext": text[start + offset:start + stop],
        "next_offset": stop if stop < size else None,
        "has_more": stop < size,
    }
