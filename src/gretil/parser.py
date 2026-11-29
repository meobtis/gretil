"""Read a GRETIL TEI XML file or a legacy GRETIL HTML file into metadata and Units (see ir.py)."""

import re
from typing import Any, Dict, List, Optional

from lxml import etree

from .ir import BC, BO, IC, IO, L_MARK, OWN_LINE, SC, SO, Document, Unit, ledger

TEI = "{http://www.tei-c.org/ns/1.0}"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
LB_NUMBERED, LB_PLAIN = "", ""
EMPH = {"bold": (BO, BC), "it": (IO, IC), "italic": (IO, IC), "strikethrough": (SO, SC)}


def local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def plain(el) -> str:
    return " ".join("".join(el.itertext()).split()) if el is not None else ""


def id_number(value: str, pada: bool = False) -> Optional[str]:
    """The section or verse number inside an xml:id or n value, without the text's siglum (and pāda letters)."""
    if not value:
        return None
    value = value.strip()
    if re.search(r"(^|_)p\d{3,}$", value):  # generated paragraph ids
        return None
    m = re.match(r"^[^\d_*]*?_+(.*)$", value)
    if m:
        rest = m.group(1)
    elif re.match(r"^\d", value):
        rest = value
    elif re.match(r"^v\d+$", value):
        rest = value[1:]
    else:
        m = re.match(r"^[^\W\d_]+\.?(\d.*)$", value)
        if not m:
            return None
        rest = m.group(1)
    rest = re.sub(r"/\d+$", "", rest) if re.search(r"\d.*\.\d.*/\d+$", rest) else rest
    if pada:
        rest = re.sub(r"(?<=\d)(?:[a-h]{1,4}|\.[a-h])$", "", rest)
    rest = rest.strip(" -_.,/")
    return rest if re.search(r"\d", rest) else None


def squash(text: str) -> str:
    """One verse line: source wraps become spaces."""
    return re.sub(r"\s+", " ", text).strip()


def resolve_breaks(text: str) -> str:
    """<lb/>: join a hyphenated word; a numbered (manuscript) break inside a word joins it; otherwise a space."""

    def hyphen(m):
        ledger.remove("lb-hyphen", "-")
        return m.group(1)

    text = re.sub(rf"-([{BO}-{SC}]*)[{LB_NUMBERED}{LB_PLAIN}]\s*", hyphen, text)
    text = text.replace(LB_NUMBERED, "")
    return re.sub(rf"\s*{LB_PLAIN}\s*", " ", text)


class TeiReader:
    def __init__(self, page_note):
        self.doc = Document()
        self.page_note = page_note  # says whether a note is only a printed page number

    # -- inline content ---------------------------------------------------------------------------------------------

    def inline(self, el, out: List, depth: int, in_note: bool = False):
        """Append the content of el to out: strings, and Units for blocks found inside running text."""
        if el.text:
            out.append(el.text)
        for child in el:
            self.node(child, out, depth, in_note)
            if child.tail:
                out.append(child.tail)

    def text_of(self, el, depth: int = 2, in_note: bool = True) -> str:
        out: List = []
        self.inline(el, out, depth, in_note)
        return "".join(x if isinstance(x, str) else " " + " ".join(x.lines) + " " for x in out)

    def node(self, el, out: List, depth: int, in_note: bool):
        tag = local(el)
        if not tag:
            return
        if tag == "pb":
            return
        if tag == "lb":
            out.append(LB_NUMBERED if el.get("n") else LB_PLAIN)
        elif tag == "gap":
            if not len(el) and not (el.text or "").strip():
                out.append("[...]")
        elif tag == "choice":
            self.choice(el, out, depth, in_note)
        elif tag == "app":
            self.app(el, out, depth, in_note)
        elif tag == "note":
            self.note(el, out, depth, in_note)
        elif tag == "milestone":
            name = (el.get("n") or "").strip()
            if name:
                ledger.add("speaker", name)
                out.append(f"\n{OWN_LINE}{name}\n")
        elif tag in ("lg", "l", "p", "list", "div", "head", "trailer") or (
            tag in ("q", "seg", "quote") and el.find(f".//{TEI}lg") is not None
        ):
            if in_note and tag == "l":
                out.append("\n")
            out.extend(self.block(el, depth, in_note))
        else:
            mark = EMPH.get(el.get("rend", "")) if tag in ("hi", "foreign", "mentioned", "title", "del", "ref") else None
            if mark:
                out.append(mark[0])
            self.inline(el, out, depth, in_note)
            if mark:
                out.append(mark[1])

    def choice(self, el, out, depth, in_note):
        kids = {local(c): c for c in el}
        main = next((kids[k] for k in ("corr", "reg", "expan") if k in kids), None)
        if main is None:
            main = el[0]
        self.node_content(main, out, depth, in_note)
        for c in el:
            if c is not main:
                label = {"orig": "orig.", "sic": "sic"}.get(local(c), local(c))
                self.alternative(label, self.text_of(c), out, in_note)

    def app(self, el, out, depth, in_note):
        readings = [c for c in el if local(c) in ("lem", "rdg")]
        if not readings:
            self.inline(el, out, depth, in_note)
            return
        main = next((c for c in readings if local(c) == "lem"), readings[0])
        self.node_content(main, out, depth, in_note)
        for c in [main] + [r for r in readings if r is not main]:
            wit = " ".join(w.lstrip("#") for w in (c.get("wit") or "").split())
            if c is main:
                if wit and len(readings) > 1:
                    self.alternative("text:", wit, out, in_note, label_added=True)
                continue
            body = self.text_of(c)
            ledger.add("witness", wit)
            self.alternative("var.", f"{body} {wit}".strip(), out, in_note)

    def node_content(self, el, out, depth, in_note):
        self.inline(el, out, depth, in_note)

    def alternative(self, label: str, body: str, out, in_note: bool, label_added: bool = False):
        body = squash(body)
        if not body:
            return
        if label_added:
            ledger.add("witness", body)
        ledger.add("footnote-label", label)
        text = f"{label} {body}"
        if in_note:
            out.append(f" [{text}]")
        else:
            out.append(self.doc.ref([Unit("prose", [text])]))

    def note(self, el, out, depth, in_note):
        kind = el.get("type") or ""
        text = plain(el)
        if not text:
            return
        if self.page_note(el, text):
            ledger.remove("page-note", "".join(el.itertext()))
            return
        if kind == "subheading":
            out.append(Unit("head", [squash(self.text_of(el))], level=min(depth + 1, 4)))
            return
        if kind == "commentary":
            out.extend(self.blocks_of(el, depth, False))
            return
        target = (el.get("corresp") or el.get("target") or "").split()
        target = target[0].lstrip("#") if target else None
        if in_note:
            out.append(" [")
            self.inline(el, out, depth, True)
            out.append("] ")
            return
        units = self.blocks_of(el, depth, True)
        if not units:
            return
        out.append(self.doc.ref(units, target))  # labels.attach_notes moves it to its target

    # -- blocks -----------------------------------------------------------------------------------------------------

    def blocks_of(self, el, depth, in_note) -> List[Unit]:
        """The content of a container (note, div, body, q) as Units."""
        out: List = []
        self.inline(el, out, depth, in_note)
        return self.group(out)

    def wrapped_lines(self, items: List) -> List:
        """GRETIL's conversion tagged some wrapped source lines of running prose as verse lines (<l>). Where such a
        line begins in the middle of a sentence, the <l> elements of that paragraph are read as source lines."""
        before = ""
        broken = False
        for item in items:
            if isinstance(item, str):
                before += item
            else:
                text = re.sub(rf"[{BO}-{SC}\s]|\ue100.\ue101|[\ue401\ue402]", "", before)
                if item.kind == "line" and text and not re.search(r"[|/।॥.;:?!)\]\-0-9]$", text):
                    broken = True
                before = ""
        if not broken:
            return self.rejoin_halves(items)
        return [f"\n{L_MARK}" + "\n".join(x.lines) + "\n"
                if not isinstance(x, str) and x.kind == "line" and not any(x.line_numbers) else x for x in items]

    def rejoin_halves(self, items: List) -> List:
        """A first half-verse left as loose text before the tagged line that completes it: the two make one stanza."""
        out: List = []
        buf: List = []
        for item in items:
            if isinstance(item, str):
                buf.append(item)
                continue
            if item.kind == "line" and len(item.lines) == 1:
                text = "".join(buf)
                lines = [x.strip() for x in text.split("\n")]
                lines = [x for x in lines if re.sub(r"[\ue000-\ue005\s]|\ue100.\ue101", "", x)]
                if len(lines) == 1:
                    first = re.sub(r"\ue100.\ue101", "", lines[0]).strip()
                    if 8 < len(first) <= 130 and re.search(r"(?<![|/])[|/।]$", first) and item.lines[0].count(" ") > 1 \
                            and re.search(r"(//|\|\||॥)", item.lines[0]):
                        item = Unit("verse", [lines[0]] + item.lines, refs=item.refs,
                                    line_numbers=[None] + item.line_numbers)
                        buf = []
            out.extend(buf)
            out.append(item)
            buf = []
        return out + buf

    def group(self, items: List, refs: Optional[List[str]] = None, rend: str = "") -> List[Unit]:
        units: List[Unit] = []
        buf: List[str] = []
        pending = ""

        def flush():
            nonlocal pending
            text = resolve_breaks("".join(buf))
            buf.clear()
            if not text.strip():
                return
            if not re.sub(rf"[{BO}-{SC}\s]|.", "", text):
                # only footnote marks between blocks: keep them with the block before
                marks = "".join(re.findall(".", text))
                if units and units[-1].lines:
                    units[-1].lines[-1] += marks
                else:
                    pending += marks
                return
            lines = text.split("\n")
            mark = EMPH.get(rend)
            if mark:
                lines = [mark[0] + x.strip() + mark[1] if x.strip() else x for x in lines]
            units.append(Unit("prose", lines))
            if pending:
                units[-1].lines.insert(0, pending)
                pending = ""

        for item in items:
            if isinstance(item, str):
                buf.append(item)
            else:
                flush()
                if pending and item.lines:
                    item.lines[0] = pending + item.lines[0]
                    pending = ""
                units.append(item)
        flush()
        if pending:
            units.append(Unit("prose", [pending]))
        if refs:
            first = next((u for u in units if u.kind != "head"), None)
            if first:
                last = [u for u in units if u.kind != "head"][-1]
                last.refs.extend(refs)
        return units

    def block(self, el, depth: int, in_note: bool = False) -> List[Unit]:
        tag = local(el)
        refs = [v for v in (el.get(XML_ID),) if v]
        rend = el.get("rend", "")
        if tag == "div":
            return self.div(el, depth)
        if tag == "head":
            text = squash(resolve_breaks(self.text_of(el, depth, in_note=False)))
            return [Unit("head", [text], level=min(depth, 4))] if text else []
        if tag == "lg":
            return self.lg(el, depth, in_note)
        if tag == "l":
            text = squash(resolve_breaks(self.line_text(el, depth, in_note)))
            if not text:
                return []
            mark = EMPH.get(rend)
            if mark:
                text = mark[0] + text + mark[1]
            lines, nums = self.split_own_lines(text, None if in_note else
                                               id_number(el.get(XML_ID) or el.get("n") or "", pada=True))
            return [Unit("line", lines, refs=refs, line_numbers=nums)]
        if tag == "list":
            lines = []
            for c in el:
                if local(c):
                    lines.append(squash(self.text_of(c, depth, in_note)))
                if c.tail and c.tail.strip():
                    lines.append(squash(c.tail))
            if el.text and el.text.strip():
                lines.insert(0, squash(el.text))
            return [Unit("lines", [x for x in lines if x])]
        out: List = []
        self.inline(el, out, depth, in_note)
        if tag == "p":
            out = self.wrapped_lines(out)
        units = self.group(out, refs, rend)
        if tag in ("p", "trailer") and units and not in_note:
            number = id_number(el.get(XML_ID) or el.get("n") or "")
            prose = [u for u in units if u.kind == "prose"]
            if number and prose:
                prose[-1].number = number
        return units

    def line_text(self, el, depth, in_note) -> str:
        out: List = []
        self.inline(el, out, depth, in_note)
        text = ""
        for x in out:
            if isinstance(x, str):
                # source wraps inside a verse line are spaces; speaker lines keep their marks
                text += x if OWN_LINE in x else x.replace("\n", " ")
            else:
                text += " " + " ".join(x.lines) + " "
        return text

    def split_own_lines(self, text: str, number: Optional[str]):
        parts = [p.strip() for p in text.split("\n") if p.strip()]
        nums = [None if p.startswith(OWN_LINE) else number for p in parts]
        return parts, nums

    def lg(self, el, depth, in_note) -> List[Unit]:
        before: List[Unit] = []
        after: List[Unit] = []
        lines: List[str] = []
        nums: List[Optional[str]] = []
        refs = [v for v in (el.get(XML_ID),) if v]
        mark = EMPH.get(el.get("rend", ""))
        pending = ""

        def add(text: str, number=None):
            nonlocal pending
            for part in resolve_breaks(text).split("\n"):
                part = squash(part)
                if not part:
                    continue
                if mark and not part.startswith(OWN_LINE):
                    part = mark[0] + part + mark[1]
                lines.append(pending + part)
                nums.append(None if part.startswith(OWN_LINE) else number)
                pending = ""

        if el.text and el.text.strip():
            add(el.text)
        for c in el:
            tag = local(c)
            if tag == "l":
                number = None if in_note else id_number(c.get(XML_ID) or c.get("n") or "", pada=True)
                if c.get(XML_ID):
                    refs.append(c.get(XML_ID))
                text = self.line_text(c, depth, in_note)
                m = EMPH.get(c.get("rend", ""))
                if m:
                    text = m[0] + squash(text) + m[1]
                add(text, number)
            elif tag:
                out: List = []
                self.node(c, out, depth, in_note)
                for item in out:
                    if isinstance(item, str):
                        if OWN_LINE in item:
                            add(item)
                        elif tag in ("note", "pb", "lb", "app", "choice", "gap") or "" in item:
                            marks = item if item.strip().startswith("") else None
                            if marks and lines:
                                lines[-1] += item.strip()
                            elif marks:
                                pending += item.strip()
                            else:
                                add(item)
                        else:
                            add(item)
                    elif item.kind == "head":
                        (after if lines else before).append(item)
                    else:
                        add("\n".join(item.lines))
            if c.tail and c.tail.strip():
                add(c.tail)
        if pending:
            if lines:
                lines[-1] += pending
            else:
                lines.append(pending)
                nums.append(None)
        number = None
        if not in_note:
            number = id_number(el.get(XML_ID) or "", pada=True) or id_number(el.get("n") or "", pada=True)
        unit = Unit("verse", lines, number=number, line_numbers=nums, refs=refs)
        extra = (el.get("n") or "").strip()
        if not in_note and re.match(r"^\(.*\)$|^\d+ \[.*\]$", extra) and lines:
            # a cross reference that the source gives only as an attribute
            ledger.add("lg-reference", extra)
            lines[-1] += " " + extra
        return before + ([unit] if lines else []) + after

    def div(self, el, depth: int) -> List[Unit]:
        refs = [v for v in (el.get(XML_ID),) if v]
        out: List = []
        if el.text:
            out.append(el.text)
        for c in el:
            if local(c) == "div":
                out.extend(self.div(c, depth + 1))
            elif local(c) == "head":
                out.extend(self.block(c, depth))
            else:
                self.node(c, out, depth, False)
            if c.tail:
                out.append(c.tail)
        units = self.group(out, refs)
        number = (el.get("n") or "").strip()
        if "_" in number:  # the attribute repeats the siglum
            number = id_number(number) or number
        number = number or id_number(el.get(XML_ID) or "")
        if number and re.search(r"\d", number):
            kind = (el.get("type") or "").strip()
            own = [c for c in el if local(c) == "head"]
            content = [u for u in units if u.kind != "head"]
            only = content[0].number if len(content) == 1 else None
            if not own and only and re.findall(r"\d+", only)[-1] == re.findall(r"\d+", number)[-1]:
                pass  # the one verse or paragraph of the division carries the number
            elif not own:
                words = f"{kind[:1].upper()}{kind[1:]} {number}".strip()
                ledger.add("div-heading", words)
                units.insert(0, Unit("head", [words], level=min(depth, 4)))
            elif not has_number(plain(own[0]), number):
                for u in units:
                    if u.kind == "head":
                        ledger.add("div-number", number)
                        u.lines[0] = f"{number}. {u.lines[0]}"
                        break
        return units

    def read(self, root) -> Document:
        text = root.find(f".//{TEI}text")
        if text is None:
            return self.doc
        for part in text:
            if local(part) in ("front", "body"):
                out: List = []
                if part.text:
                    out.append(part.text)
                for c in part:
                    if local(c) == "div":
                        out.extend(self.div(c, 2))
                    else:
                        self.node(c, out, 2, False)
                    if c.tail:
                        out.append(c.tail)
                self.doc.units.extend(self.group(out))
            elif local(part):
                self.doc.units.extend(self.block(part, 2))
        return self.doc


def roman(n: int) -> str:
    out = ""
    for value, letters in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= value:
            out += letters
            n -= value
    return out


def has_number(head: str, number: str) -> bool:
    last = re.findall(r"\d+", number)[-1]
    if re.search(rf"(?<!\d)0*{int(last)}(?!\d)", head):
        return True
    return bool(re.search(rf"\b{roman(int(last))}\b", head, re.I)) if int(last) < 400 else False


def parse_tei_xml(xml_content: bytes, page_note=lambda el, text: False, text: bool = True) -> Dict[str, Any]:
    """Parse a GRETIL TEI XML document into metadata and Units."""
    root = etree.fromstring(xml_content, etree.XMLParser(recover=True, huge_tree=True))

    def find(parent, name):
        return None if parent is None else parent.find(f".//{TEI}{name}")

    def stripped(el) -> str:  # as GRETIL header values have always been read: pieces stripped and joined
        return "".join(s.strip() for s in el.itertext()) if el is not None else ""

    header = find(root, "teiHeader")
    title_stmt = find(header, "titleStmt")
    contributors = []
    if title_stmt is not None:
        for resp in title_stmt.iter(f"{TEI}respStmt"):
            r, n = find(resp, "resp"), find(resp, "name")
            if r is not None and n is not None:
                contributors.append(f"{stripped(r)}: {stripped(n)}")
    profile = find(header, "profileDesc")
    return {
        "title": stripped(find(title_stmt, "title")),
        "author": stripped(find(title_stmt, "author")),
        "source_bibl": stripped(find(find(header, "sourceDesc"), "bibl")),
        "contributors": contributors,
        "licence": stripped(find(find(header, "publicationStmt"), "licence")),
        "keywords": [stripped(t) for t in profile.iter(f"{TEI}term")] if profile is not None else [],
        "document": TeiReader(page_note).read(root) if text else None,
    }
