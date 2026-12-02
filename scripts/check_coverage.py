"""Check that nothing was lost in the conversion.

Usage: uv run python scripts/check_coverage.py [--texts DIR] [text id ...]

For every text, the converter records what it takes out of the source (page, folio and line references, sigla,
repeated numbers) and what it adds (numbers and headings that the source gives only as attributes, footnote labels).
This script converts each cached text again and checks that, with those two lists, the letters and the figures of the
source are exactly those of the Markdown file in texts/, and that the file is what a new conversion would write.
"""

import collections
import html
import multiprocessing
import re
import sys
import unicodedata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from gretil.config import RAW_LEGACY_DIR, RAW_XML_DIR, TEXTS_DIR  # noqa: E402
from gretil.converter import GRETILConverter  # noqa: E402
from gretil.ir import ledger  # noqa: E402
from gretil.parser import TEI, read_xml  # noqa: E402


def letters(text: str) -> collections.Counter:
    return collections.Counter(c for c in unicodedata.normalize("NFC", text) if unicodedata.category(c)[0] in "LM")


def figures(text: str) -> collections.Counter:
    return collections.Counter(c for c in text if c.isdigit())


def source_text(entry: dict) -> str:
    """The text of the source file: the TEI <text> element, or what follows the last rule of a legacy page."""
    if entry.get("file_type", "tei_xml") != "tei_xml":
        page = (RAW_LEGACY_DIR / f"{entry['id']}.htm").read_text(encoding="utf-8", errors="ignore")
        page = re.split(r"<hr[^>]*>", page, flags=re.I)[-1]
        page = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", page)
        page = re.sub(r"(?s)<!--.*?-->", " ", page)
        page = re.sub(r"(?i)<br\s*/?>|</?(p|div|tr|table|h\d)\b[^>]*>", "\n", page)
        return html.unescape(re.sub(r"(?s)</?[A-Za-z][^<>]*>", "", page))
    root = read_xml((RAW_XML_DIR / f"{entry['id']}.xml").read_bytes())
    parts = []

    def walk(el):
        if isinstance(el.tag, str):
            parts.append(el.text or "")
            for child in el:
                walk(child)
                parts.append(child.tail or "")

    text = root.find(f".//{TEI}text")
    if text is not None:
        walk(text)
    return "".join(parts)


def check(item):
    entry, path = item
    converter = GRETILConverter()
    ledger.clear()
    parsed = converter.parse_entry(entry)
    markdown, renderer = converter.render(entry, parsed)
    body = re.sub(r"(?<!\\)\[\^\d+\]:?|</?su[pb]>", "", markdown.split("---\n", 2)[2])
    source = source_text(entry)
    problems = []
    if Path(path).read_text(encoding="utf-8") != markdown:
        problems.append("the file differs from a new conversion")
    for name, count in (("letters", letters), ("figures", figures)):
        expected = count(source) + count(parsed["title"])
        for texts in ledger.added.values():
            for text in texts:
                expected.update(count(text))
        for texts in ledger.removed.values():
            for text in texts:
                expected.subtract(count(text))
        got = count(body)
        difference = {c: got[c] - expected[c] for c in set(got) | set(expected) if got[c] != expected[c]}
        if difference:
            problems.append(f"{name} unaccounted for: {dict(sorted(difference.items(), key=lambda x: -abs(x[1]))[:8])}")
    removed = {rule: len(texts) for rule, texts in ledger.removed.items()}
    return entry["id"], problems, removed, renderer.joins, renderer.hyphen_joins


def main() -> None:
    entries = {e["id"]: e for e in GRETILConverter().load_manifest()}
    arguments, texts_dir = sys.argv[1:], TEXTS_DIR
    if arguments[:1] == ["--texts"]:
        texts_dir, arguments = Path(arguments[1]), arguments[2:]
    items = []
    for path in sorted(texts_dir.glob("**/*.md")):
        if path.name == "CATALOG.md":
            continue
        gretil_id = yaml.safe_load(path.read_text(encoding="utf-8").split("---\n", 2)[1])["gretil_id"]
        if not arguments or gretil_id in arguments:
            items.append((entries[gretil_id], str(path)))
    totals, joins, hyphens, bad = collections.Counter(), 0, 0, 0
    with multiprocessing.Pool() as pool:
        for gretil_id, problems, removed, spaced, hyphened in pool.imap(check, items):
            totals.update(removed)
            joins += spaced
            hyphens += hyphened
            if problems:
                bad += 1
                print(gretil_id, "; ".join(problems))
    print("taken out, by rule:", dict(sorted(totals.items())))
    print(f"manuscript lines joined: {joins} with a space, {hyphens} at a hyphen")
    print(f"{len(items)} texts checked; {bad} with problems")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
