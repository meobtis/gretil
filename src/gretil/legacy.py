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


def numbered_verses(text: str) -> List[Unit]:
    """A text whose stanzas are set off by blank lines and end with their number, sometimes on a line of its own."""
    units = []
    for chunk in chunks(text):
        lines = [" ".join(x.split()) for x in chunk]
        if re.search(r"(?:^|\s)\d+\.\d+$", lines[-1]):
            if len(lines) > 1 and re.fullmatch(r"\d+\.\d+", lines[-1]):
                number = lines.pop()
                lines[-1] = f"{lines[-1]} {number}"
            units.append(Unit("verse", lines))
        else:
            units.append(Unit("prose", lines))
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
        if not words:  # a code with no text on its line
            continue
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
# "02,001.001a", prose "01,001.001A", inserted passages "04,005.029d@004A_0001" or "08,051.030d*0761A_01", their
# speakers "01,001.062d@001=0057" or "…_0000", and the few codes that are mistyped ("083.082d013_0001")
MBH = re.compile(
    r"^(?P<verse>\d\d,\d{3}\.\d+(?:[A-Za-z]?[*@]\d+(?:[A-Z]|[a-z](?=_))?|[a-z]\d+(?=_))?)"
    r"(?P<pada>[A-Za-z]*)(?P<sub>(?:[_=\-]\d+)?)\s*"
)


def bhg(m, line):
    words = line[: m.start()].strip()
    after = f" [={m.group(3)}]" if m.group(3) else ""
    return words, m.group(1), after, not m.group(2) and bool(SPEAKER.search(words))


def mbh(m, line):
    words = line[m.end():].strip()
    speaker = bool(re.fullmatch(r"=\d+|_0+", m.group("sub"))) or not m.group("pada") and bool(SPEAKER.search(words))
    return words, m.group("verse"), "", speaker and bool(words)


LICENCE = "GRETIL legacy reference"

# What the headers of the legacy pages say: contributors, printed edition and any further notice on use. The pages have
# no fields, only a few lines of prose, so what they say is set down here as it stands.
HEADERS: Dict[str, Dict[str, Any]] = {
    "adhsatpu": {
        "contributors": ["Input by Klaus Wille"],
        "source_bibl": "Toru Tomabechi: Adhyardhaśatikā Prajñāpāramitā, Sanskrit and Tibetan Texts critically edited, "
                       "Beijing/Vienna 2009 (Sanskrit Texts from the Tibetan Autonomous Region, 5).",
    },
    "avs___u": {
        "contributors": [
            "Input by Vladimir Petr and Petr Vavrousek.",
            "TITUS redaction by Jost Gippert (31 January 1997).",
            "Text of Books 11-20 improved by Arlo Griffiths, Leiden 18 May 2000 and Philipp Kubisch, Bonn 13 March 2007.",
            "Revised by Arlo Griffiths, August 2009.",
        ],
        "source_bibl": "Gli inni dell' Atharvaveda (Saunaka), trasliterazione a cura di Chatia Orlandi, Pisa 1991, "
                       "collated with the ed. R. Roth and WḌ. Whitney: Atharva Veda Sanhita, Berlin 1856.",
    },
    "bhgce__u": {
        "contributors": ["On the basis of the text entered by Muneo Tokunaga et al., revised by John Smith, Cambridge",
                         "Revised GRETIL version"],
        "source_bibl": "BORI edition of the Mahabharata",
    },
    "jvkasipu": {
        "contributors": ["Input by Ms. Mari Minamino, Kyoto"],
        "source_bibl": "Aryendra Sharma (ed.): Kasika - a commentary on Panini's grammar by Vamana and Jayaditya. "
                       "Hyderabad : Osmania University, Sanskrit Academy 1969-1985 (Samskrtaparisadgranthavali, 17-)",
    },
    "maitrs_au": {
        "contributors": ["Input by Thesaurus Indogermanischer Text- und Sprachmaterialien (TITUS)",
                         "Electronically prepared by Makoto Fushimi, Osaka, 2015",
                         "TITUS version by Jost Gippert, Frankfurt a/M, 5.5.2016"],
        "source_bibl": "Schroeder, Leopold von: Maitrāyaṇī Saṃhitā. Die Saṃhitā der Maitrāyaṇīya-Śākhā. Leipzig : "
                       "1881-1886. Repr. Wiesbaden : 1970-1972",
        "licence": LICENCE + ". This file is based on the text available at "
                   "http://titus.uni-frankfurt.de/texte/etcs/ind/aind/ved/yvs/ms/ms.htm. It is provided under the "
                   "following notice on copyright and etiquette: All texts that can be downloaded via http from the "
                   "TITUS server can be used freely for scholarly purposes, provided that they are quoted as sources "
                   "and the name(s) of the editor(s) and the date of last changes are indicated in publications. The "
                   "texts must not be used for any kind of commercial usage. Downloading of some of the texts is "
                   "restricted to members of the TITUS project. (http://titus.uni-frankfurt.de/texte/titus.htm#titus)",
    },
    "mbh_01_u": {
        "contributors": ["On the basis of the text entered by Muneo Tokunaga et al., revised by John Smith, Cambridge, "
                         "et al."],
        "source_bibl": "",
        "licence": LICENCE + ". Electronic text (C) Bhandarkar Oriental Research Institute, Pune, India, 1999",
    },
    "mvir_sau": {
        "contributors": ["Input by members of the Sansknet project"],
        "source_bibl": "Vishnu Prasada Bhandari (ed.), Benares 1935 (Chowkhamba Sanskrit Series; 30, XIII)",
    },
    "saivrliu": {
        "contributors": ["Dominic Goodall, Reinhold Gruenendahl, Oliver Hellwig, Harunaga Isaacson, Nibedita Rout, "
                         "S.A.S. Sarma, R. Sathyanarayanan, Peter Schreiner, Somadeva Vasudeva, Mei Yang"],
        "source_bibl": "",
    },
    "sb_01_u": {
        "contributors": ["Data input by H.S. Ananthanarayana and W. P. Lehman."],
        "source_bibl": "",
    },
}

BORI = LICENCE + ". Electronic text (C) Bhandarkar Oriental Research Institute, Pune, India, 1999"
for n in range(2, 19):
    HEADERS[f"mbh_{n:02d}_u"] = HEADERS["mbh_01_u"]
HEADERS["avs_acu"] = HEADERS["avs___u"]
HEADERS["maitrs_pu"] = dict(HEADERS["maitrs_au"], contributors=[
    "Input by Thesaurus Indogermanischer Text- und Sprachmaterialien (TITUS)",
    "Electronically prepared by Makoto Fushimi, Osaka, 2015",
    "TITUS version by Jost Gippert, Frankfurt a/M, 5.5.2016"])
HEADERS.update({
    "hv_cumiu": {
        "contributors": ["Input by Atul Agarwala, J. Wayne Bass, Julie Bélanger, Peter Bisschop, Horst Brinkhaus, John "
                         "Brockington, Eva De Clercq, André Couture, James Fitzgerald, Arlo Griffiths, N. Hanemann, "
                         "Petteri Koskikallio, Kreshimir Krnic, Anne Mossner, Luther Obrock, François Painchaud, Utz "
                         "Podzeit, Peter Schreiner, Sandra Smets, Renate Söhnen-Thieme, Christophe Vielle, Andreas "
                         "Viethsen"],
        "source_bibl": "Based on the ed. by Parashuram Lakshman Vaidya, Poona : Bhandarkar Oriental Research Institute 1969",
    },
    "gorst_iu": {"contributors": [], "source_bibl": ""},
    "mrgt14iu": {
        "contributors": ["Input by Dominic Goodall"],
        "source_bibl": "Padas 1 and 4 based on the edition by Madhusudan Kaul Shastri, Bombay (Srinagar) : Nirnayasagara "
                       "Press, 1930 (Kashmir Series of Texts and Studies, 50). Pada 3 based on the edition by N.R. "
                       "Bhatt: Mṛgendrāgama (Kriyāpāda et Caryāpāda), avec le commentaire de Bhaṭṭa-Nārāyaṇakaṇṭha, "
                       "Pondicherry : Institut Français d'Indologie, 1962 (Publications de l'Institut Français "
                       "d'Indologie, 23).",
    },
    "bhagvg_u": {"contributors": [], "source_bibl": ""},
})
for n in range(2, 15):
    HEADERS[f"sb_{n:02d}_u"] = HEADERS["sb_01_u"]

# Indexes of verse quarters: every line is an entry with its reference.
INDEXES = {"saivrliu", "hv_cumiu", "gorst_iu", "mrgt14iu"}

# What stands in a page's text but is no part of it, and is taken out: in Śatapatha-Brāhmaṇa 14 the header of an
# e-mail, in the middle of a word.
NOT_TEXT = {"sb_14_u": r"(?s)(?<=tadru)\s*(?:<BR>\s*)+=====.*?-status:\s*(?:<BR>\s*)+(?=cito)"}

# Damaged characters of single legacy pages.
CHARACTERS = {"maitrs_au": [("π", "ṝ")], "maitrs_pu": [("π", "ṝ")]}


def header_fields(lines: List[str]) -> Dict[str, Any]:
    """Contributors and edition read from the header of a page that HEADERS does not list."""
    lines = [l.lstrip("% ").strip() for l in lines]
    names = re.compile(r"(?i)^(data input|input|revised|text entered|on the basis of the text|electronically)")
    return {
        "contributors": [l for l in lines if names.match(l) or re.search(r"\brevised by\b", l)],
        "source_bibl": next((l for l in lines if re.match(r"(?i)(text )?based on", l)), ""),
    }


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
    if file_id in NOT_TEXT:
        for m in re.finditer(NOT_TEXT[file_id], text_part):
            ledger.remove("not-text", html.unescape(re.sub(r"(?s)</?[A-Za-z][^<>]*>", "", m.group(0))))
        text_part = re.sub(NOT_TEXT[file_id], "", text_part)
    text_part = text_part.replace("<>", " ")  # the separator after the references of Mahābhārata 10
    for old, new in CHARACTERS.get(file_id, []):
        found = text_part.count(old)
        for _ in range(found):
            ledger.remove("character", old)
            ledger.add("character", new)
        text_part = text_part.replace(old, new)
    text = body_text(text_part, doc)
    if file_id == "bhgce__u":
        doc.units = verse_codes(text, BHG, bhg)
    elif re.fullmatch(r"mbh_\d\d_u", file_id):
        doc.units = verse_codes(text, MBH, mbh)
    elif file_id == "bhagvg_u":
        doc.units = numbered_verses(text)
    elif file_id in INDEXES:
        doc.units = [Unit("lines", [" ".join(x.split()) for x in c]) for c in chunks(text)]
    else:
        doc.units = plain_units(text)

    header_soup = BeautifulSoup(header_part, "html.parser")
    header_lines = [l.strip() for l in header_soup.get_text().splitlines() if l.strip()]
    fields = HEADERS.get(file_id) or header_fields(header_lines)

    return {
        "title": title or (header_lines[0] if header_lines else "Untitled"),
        "author": "",
        "source_bibl": fields["source_bibl"],
        "contributors": fields["contributors"],
        "licence": fields.get("licence", LICENCE),
        "keywords": [],
        "document": doc,
    }
