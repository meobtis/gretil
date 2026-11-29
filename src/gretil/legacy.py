"""Read a legacy GRETIL .htm file into metadata and Units."""

import html
import re
from typing import Any, Dict, List

from bs4 import BeautifulSoup

from .ir import BC, BO, IC, IO, OWN_LINE, Document, Unit, ledger

SPEAKER = re.compile(r"\b(?:uvāca|ūcuḥ|uvāca:)\s*$")


def body_text(markup: str, doc: Document) -> str:
    """The text part of the page as lines: one per <br>, bold and italics marked, notes (red) as footnotes."""
    markup = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", markup)

    def note(m):
        body = html.unescape(re.sub(r"(?s)<[^>]+>", " ", m.group(1)))
        body = " ".join(body.split())
        return doc.ref([Unit("prose", [body])]) if body else ""

    markup = re.sub(r'(?is)<span class="red">(.*?)</span>', note, markup)
    markup = markup.replace("\r\n", "\n").replace("\r", "\n")
    markup = re.sub(r"(?i)<br\s*/?>\n?", "\x00", markup)
    markup = re.sub(r"(?i)</?(p|div|tr|table|h\d)\b[^>]*>", "\x00", markup)
    markup = markup.replace("\n", " ").replace("\x00", "\n")
    markup = re.sub(r"(?is)<(b|strong)\b[^>]*>(.*?)</\1>", lambda m: BO + m.group(2) + BC, markup)
    markup = re.sub(r"(?is)<(i|em)\b[^>]*>(.*?)</\1>", lambda m: IO + m.group(2) + IC, markup)
    markup = re.sub(r"(?s)<!--.*?-->|</?[A-Za-z][^<>]*>", "", markup)
    return html.unescape(markup)


def chunks(text: str) -> List[List[str]]:
    result, current = [], []
    for line in text.split("\n"):
        if line.strip():
            current.append(line.rstrip())
        elif current:
            result.append(current)
            current = []
    if current:
        result.append(current)
    return result


def plain_units(text: str) -> List[Unit]:
    units = []
    for chunk in chunks(text):
        # lines indented in the source are verse lines
        kind = "verse" if all(x.startswith("\xa0\xa0") for x in chunk) else "prose"
        units.append(Unit(kind, [" ".join(x.split()) for x in chunk]))
    return units


def verse_codes(text: str, pattern: re.Pattern, build) -> List[Unit]:
    """Texts whose every line carries a verse-and-line code: lines of one verse form a stanza, numbered once."""
    units: List[Unit] = []
    current: List[str] = []
    state = {"key": None, "number": "", "after": ""}

    def flush():
        if current:
            if state["number"]:
                number = f"|| {state['number']} ||{state['after']}"
                current[-1] = f"{current[-1]} {number}"
                ledger.add("kept-number", number)
            units.append(Unit("verse", list(current)))
            current.clear()
        state.update(key=None, number="", after="")

    for raw in text.split("\n"):
        line = " ".join(raw.split())
        if not line:
            continue
        m = pattern.search(line)
        if not m:
            flush()
            units.append(Unit("prose", [line]))
            continue
        words, number, after, speaker = build(m, line)
        ledger.remove("line-code", m.group(0))
        if speaker:
            flush()
            units.append(Unit("prose", [OWN_LINE + words]))
            continue
        if number != state["key"]:
            flush()
        state.update(key=number, number=number, after=after)
        current.append(words)
    flush()
    return units


BHG = re.compile(r"\s*Bhg_(\d+\.\d+)([a-z]*)\s*(?:\[=\s*(MBh_[\d,.]+?)([a-z]*)\])?\s*$")
MBH = re.compile(r"^(\d\d,\d{3}\.\d{3}(?:[a-z]?[*@]\d+)?)([a-z]*)(?:_\d+)?\s+")


def bhg(m, line):
    words = line[: m.start()].strip()
    after = f" [={m.group(3)}]" if m.group(3) else ""
    return words, m.group(1), after, not m.group(2) and bool(SPEAKER.search(words))


def mbh(m, line):
    words = line[m.end():].strip()
    return words, m.group(1), "", not m.group(2) and bool(SPEAKER.search(words))


def parse_legacy_html(html_content: str, file_id: str = "") -> Dict[str, Any]:
    soup = BeautifulSoup(html_content, "html.parser")
    title_el = soup.find("title")
    title = title_el.get_text(strip=True) if title_el else ""

    # In legacy GRETIL files, text before <hr> contains publication info, and after the last <hr> is the text
    body = soup.find("body") or soup
    parts = re.split(r"<hr[^>]*>", str(body), flags=re.I)
    header_part = parts[0] if len(parts) > 1 else ""
    raw_parts = re.split(r"<hr[^>]*>", html_content, flags=re.I)
    text_part = raw_parts[-1]

    doc = Document()
    text = body_text(text_part, doc)
    if file_id == "bhgce__u":
        doc.units = verse_codes(text, BHG, bhg)
    elif file_id == "mbh_01_u":
        doc.units = verse_codes(text, MBH, mbh)
    elif file_id == "saivrliu":  # an index of verse quarters: every line is an entry with its reference
        doc.units = [Unit("lines", [" ".join(x.split()) for x in c]) for c in chunks(text)]
    else:
        doc.units = plain_units(text)

    header_soup = BeautifulSoup(header_part, "html.parser")
    header_lines = [l.strip() for l in header_soup.get_text().splitlines() if l.strip()]
    source_bibl = ""
    for l in header_lines:
        if l.lower().startswith("based on"):
            source_bibl = l

    return {
        "title": title or (header_lines[0] if header_lines else "Untitled"),
        "author": "",
        "source_bibl": source_bibl,
        "contributors": [l for l in header_lines if "input" in l.lower() or "by" in l.lower()],
        "licence": "GRETIL legacy reference",
        "keywords": [],
        "document": doc,
    }
