"""Read a GRETIL TEI XML file or a legacy GRETIL HTML file into metadata and Units (see ir.py)."""

import html
import re
from typing import Any, Dict, List, Optional

from lxml import etree

from .ir import (BC, BO, BSC, BSO, FN_CLOSE, FN_OPEN, IC, IO, L_MARK, OWN_LINE, PC, PO, SC, SCRIPTS, SO, Document, Unit,
                 ledger)
from .repairs import NOTE_RE, repair

TEI = "{http://www.tei-c.org/ns/1.0}"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
LB_NUMBERED, LB_PLAIN = "", ""
EMPH = {"bold": (BO, BC), "it": (IO, IC), "italic": (IO, IC), "strikethrough": (SO, SC)}
SCRIPT = {"sup": (PO, PC), "sub": (BSO, BSC)}
# Words that end with a dash introducing a quotation or an answer, not with a word divided at a line end.
QUOTATIVE = re.compile(
    r"(?:āha|āhuḥ|ukta[mṃ]|ucyate|ucyante|ucyeta|athocyeta|cet|tadyathā|brūte|brūmaḥ|vadati|vakṣyati|saṃdihyate|yojyate"
    r"|upakramate|codayati|upasthāpayati|ślokaḥ|ślokāḥ|ślokam|ayamarthaḥ|(?<![lpsṣh])atra|sūtram|kiñca|sūtre|dhāraṇyām|ityādi"
    r"|lakṣaṇam|anyathā|hovāca|vyākhyātāḥ|punaḥ|ucyate-?)$"
)
# "anyathā-" before one of these is the first member of a compound, not a word before a dash.
COMPOUND = re.compile(r"(?:rūp|yukt|yojan|siddh|khyāt)")


def quoting_dash(before: str, after: str) -> bool:
    """Whether the hyphen between ``before`` and ``after``, at a line end, is a dash before a quotation or answer."""
    m = QUOTATIVE.search(before)
    return bool(m) and not (m.group(0) == "anyathā" and COMPOUND.match(after))


def local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def plain(el) -> str:
    return " ".join("".join(el.itertext()).split()) if el is not None else ""


def element_number(el, pada: bool = False, lines: int = 1) -> Optional[str]:
    """The number an element carries as xml:id or n.

    `n` is preferred where the id is only a form of it that XML allows (an asterisk written as "x" or "add"). Pāda
    letters are taken off, but a single letter on a stanza of two or more lines numbers an inserted stanza (1.22a).
    """
    ident, n = el.get(XML_ID) or "", (el.get("n") or "").strip()
    if "*" in n and re.search(r"x|add", ident):
        ident = ""
        n = n.lstrip("* ")  if re.match(r"\*+[^\W\d]", n) else n
    if pada and lines > 1 and re.search(r"\d\.?[a-h]$", ident or n):
        pada = False
    return id_number(ident, pada) or id_number(n, pada)


def id_number(value: str, pada: bool = False) -> Optional[str]:
    """The section or verse number inside an xml:id or n value, without the text's siglum (and pāda letters)."""
    if not value:
        return None
    value = value.strip()
    m = re.match(r"^(\*+)HV_(App.*)$", value)  # the starred passages of the Harivaṃśa's appendix
    if m:
        return m.group(1) + m.group(2)
    value = re.sub(r"^YamS-\d+v_", "", value)  # a siglum with figures of its own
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
    rest = re.sub(r"(?<=\d)_[^\W\d_]{3,}(?:_[a-h]+)?$", "", rest)  # "10_uddānam_ab": the summary verses of 10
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
        before = re.sub(rf"[{BO}-{SC}]", "", m.string[max(0, m.start() - 24) : m.start()])
        if quoting_dash(before, m.string[m.end() : m.end() + 8]):  # a dash before a quotation stays
            return f"-{m.group(1)} "
        ledger.remove("lb-hyphen", "-")
        return m.group(1)

    text = re.sub(rf"-([{BO}-{SC}]*)[{LB_NUMBERED}{LB_PLAIN}]\s*", hyphen, text)
    text = text.replace(LB_NUMBERED, "")
    return re.sub(rf"\s*{LB_PLAIN}\s*", " ", text)


class TeiReader:
    def __init__(self, page_note, wrapped: bool = False, notes: Optional[List[str]] = None, stanzas: bool = False):
        self.doc = Document()
        self.page_note = page_note  # says whether a note is only a printed page number
        self.wrapped = wrapped  # the text has wrapped lines of prose tagged as verse lines
        self.notes = notes or []  # footnotes that repairs.py made out of the text
        self.stanzas = stanzas  # every line of the text is a line of verse

    def raw(self, text: str) -> str:
        """A piece of the source's text: the places where repairs.py cut out a note become footnote references."""

        def ref(m):
            return self.doc.ref([Unit("prose", [self.notes[ord(m.group(1)) - 0x100000]])])

        return NOTE_RE.sub(ref, text)

    # -- inline content ---------------------------------------------------------------------------------------------

    def inline(self, el, out: List, depth: int, in_note: bool = False):
        """Append the content of el to out: strings, and Units for blocks found inside running text."""
        if el.text:
            out.append(self.raw(el.text))
        for child in el:
            self.node(child, out, depth, in_note)
            if child.tail:
                out.append(self.raw(child.tail))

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
            name = re.sub(r"(?<= )(\**)HV_(?=App)", r"\1", name)  # the line code after a speaker, without the siglum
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
            rend = el.get("rend", "")
            mark = EMPH.get(rend) if tag in ("hi", "foreign", "mentioned", "title", "del", "ref") else None
            if rend in SCRIPT and "".join(el.itertext()).strip():
                mark = SCRIPT[rend]
            if not mark:
                self.inline(el, out, depth, in_note)
                return
            inner: List = []
            self.inline(el, inner, depth, in_note)
            if all(isinstance(x, str) for x in inner):
                out.extend([mark[0], *inner, mark[1]])
            else:  # the emphasis stands around whole blocks: it goes to their lines
                out.extend(emphasised(inner, mark))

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
        if not self.wrapped:
            return self.rejoin_halves(items)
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
                lines = [x for x in lines if re.sub(r"[\ue000-\ue009\s]|\ue100.\ue101", "", x)]
                if len(lines) == 1 or (self.stanzas and lines):
                    others, lines = lines[:-1], lines[-1:]
                    first = re.sub(r"\ue100.\ue101", "", lines[0]).strip()
                    # a half-verse closed by a single danda or "&", or a quarter without any sign (but not a
                    # heading, speaker or reference line)
                    half = re.search(r"(?:(?<![|/])[|/।]|&)$", first) \
                        or (self.stanzas and not re.search(r"\d\s*[|/]+$", first)) \
                        or (len(first) <= 100 and re.search(r"[^\W\d_]$", first) and first[:1].islower()
                            and not re.search(r"\d|uvāca$|ūcuḥ$", first))
                    if 8 < len(first) <= 160 and half \
                            and item.lines[0].count(" ") > 1 \
                            and re.search(r"//|\|\||॥|[|/]\s*\d+(?:[.,]\d+)?\s*[|/]?\s*$", item.lines[0]):
                        # the footnote marks of the lines that held only those stay with the verse
                        marks = re.compile(f"{FN_OPEN}.{FN_CLOSE}")
                        head, tail, seen = "", "", False
                        for x in "".join(buf).split("\n"):
                            if x.strip() == lines[0] and not seen:
                                seen = True
                            elif not re.sub(r"[\ue000-\ue009\s]|\ue100.\ue101", "", x):
                                if seen:
                                    tail += "".join(marks.findall(x))
                                else:
                                    head += "".join(marks.findall(x))
                        item = Unit("verse", [head + lines[0] + tail] + item.lines, refs=item.refs,
                                    line_numbers=[None] + item.line_numbers)
                        buf = ["\n".join(others)] if others else []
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
            if not re.sub(rf"[{BO}-{SC}{SCRIPTS}\s]|.", "", text):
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
            lines, nums = self.split_own_lines(text, None if in_note else element_number(el, pada=True))
            return [Unit("line", lines, refs=refs, line_numbers=nums)]
        if tag == "list":
            lines = []
            for c in el:
                if local(c):
                    lines.append(squash(self.text_of(c, depth, in_note)))
                if c.tail and c.tail.strip():
                    lines.append(squash(self.raw(c.tail)))
            if el.text and el.text.strip():
                lines.insert(0, squash(self.raw(el.text)))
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
            add(self.raw(el.text))
        for c in el:
            tag = local(c)
            if tag == "l":
                number = None if in_note else element_number(c, pada=True)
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
                add(self.raw(c.tail))
        if pending:
            if lines:
                lines[-1] += pending
            else:
                lines.append(pending)
                nums.append(None)
        number = None
        if not in_note:
            number = element_number(el, pada=True, lines=sum(1 for c in el if local(c) == "l"))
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
            out.append(self.raw(el.text))
        for c in el:
            if local(c) == "div":
                out.extend(self.div(c, depth + 1))
            elif local(c) == "head":
                out.extend(self.block(c, depth))
            else:
                self.node(c, out, depth, False)
            if c.tail:
                out.append(self.raw(c.tail))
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
                    out.append(self.raw(part.text))
                for c in part:
                    if local(c) == "div":
                        out.extend(self.div(c, 2))
                    else:
                        self.node(c, out, 2, False)
                    if c.tail:
                        out.append(self.raw(c.tail))
                self.doc.units.extend(self.group(out))
            elif local(part):
                self.doc.units.extend(self.block(part, 2))
        return self.doc


def emphasised(items: List, mark) -> List:
    """Put the marks around the text of strings and around every line of the blocks among them."""
    out: List = []
    run: List[str] = []

    def end_run():
        text = "".join(run)
        if re.sub(rf"[{BO}-{SC}{SCRIPTS}\s{LB_NUMBERED}{LB_PLAIN}]|\ue100.\ue101", "", text):
            out.extend([mark[0], text, mark[1]])
        else:
            out.extend(run)
        run.clear()

    for item in items:
        if isinstance(item, str):
            run.append(item)
            continue
        end_run()
        if item.kind != "head":
            item.lines = [
                "\n".join(mark[0] + x + mark[1] if x.strip() and not x.startswith(OWN_LINE) else x
                          for x in line.split("\n"))
                for line in item.lines
            ]
        out.append(item)
    end_run()
    return out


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


ENTITY = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def read_xml(xml_content: bytes):
    """The XML tree, with character references that GRETIL escaped twice ("&amp;#167;") resolved."""
    root = etree.fromstring(xml_content, etree.XMLParser(recover=True, huge_tree=True))

    def clean(value: str) -> str:
        return CONTROL.sub("", ENTITY.sub(lambda m: html.unescape(m.group(0)), value))

    for el in root.iter():
        if isinstance(el.tag, str):
            if el.text:
                el.text = clean(el.text)
            for name, value in el.attrib.items():
                if "&" in value:
                    el.set(name, clean(value))
        if el.tail:
            el.tail = clean(el.tail)
    return root


def squeeze(el) -> str:
    """A header element's text as one line. Elements that stand next to each other are kept apart by a space."""
    if el is None:
        return ""
    parts: List[str] = []

    def walk(node):
        if not isinstance(node.tag, str):
            return
        parts.append(node.text or "")
        for child in node:
            tail = parts[-1][-1:]
            if tail and not tail.isspace() and tail not in "([“‘\"'-/":
                first = "".join(child.itertext())[:1]
                if first and first.isalnum():
                    parts.append(" ")
            walk(child)
            rest = child.tail or ""
            done = "".join(child.itertext())[-1:]
            if rest[:1].isalnum() and done and (done.isalnum() or done in ".:;,"):
                parts.append(" ")
            parts.append(rest)

    walk(el)
    text = " ".join("".join(parts).split())
    return re.sub(r" ([,;.:)\]])", r"\1", text)


def source_edition(source_desc) -> str:
    """The printed edition(s) of the header: <bibl>, or the biblStruct, list of witnesses or list that replaces it."""
    if source_desc is None:
        return ""
    found: List[str] = []
    for child in source_desc:
        if not isinstance(child.tag, str):
            continue
        if local(child) in ("listBibl", "listWit", "list"):
            entries = [c for c in child.iter() if local(c) in ("bibl", "biblStruct", "witness", "item")]
            texts = [squeeze(c) for c in entries] or [squeeze(child)]
        else:
            texts = [squeeze(child)]
        for text in texts:
            text = re.sub(r"^[\s:;,.]+", "", text)  # an empty author before the title
            if text and text not in found:
                found.append(text)
    return " | ".join(found)


def parse_tei_xml(xml_content: bytes, page_note=lambda el, text: False, text: bool = True,
                  profile=None) -> Dict[str, Any]:
    """Parse a GRETIL TEI XML document into metadata and Units."""
    root = read_xml(xml_content)

    def find(parent, name):
        return None if parent is None else parent.find(f".//{TEI}{name}")

    def stripped(el) -> str:  # as GRETIL header values have always been read: pieces stripped and joined
        return "".join(s.strip() for s in el.itertext()) if el is not None else ""

    header = find(root, "teiHeader")
    title_stmt = find(header, "titleStmt")
    contributors = []
    if title_stmt is not None:
        for resp in title_stmt.iter(f"{TEI}respStmt"):
            r = find(resp, "resp")
            names = [squeeze(n) for n in resp.iter(f"{TEI}name")]
            names = ", ".join(n for n in names if n)
            if r is not None and names:
                contributors.append(f"{squeeze(r)}: {names}")
    licence = squeeze(find(find(header, "publicationStmt"), "licence"))
    if not licence and header is not None:
        licence = " ".join(squeeze(r) for r in header.iter(f"{TEI}ref") if r.get("type") == "licence")
    keywords = find(header, "profileDesc")
    document = None
    if text:
        wrapped, notes, stanzas = False, [], False
        if profile is not None:
            wrapped, stanzas = profile.wrapped, profile.mode == "stanza"
            body = find(root, "text")
            if body is not None:
                notes = repair(body, profile)
        document = TeiReader(page_note, wrapped, notes, stanzas).read(root)
    return {
        "title": stripped(find(title_stmt, "title")),
        "author": stripped(find(title_stmt, "author")),
        "source_bibl": source_edition(find(header, "sourceDesc")),
        "contributors": contributors,
        "licence": licence,
        "keywords": [stripped(t) for t in keywords.iter(f"{TEI}term")] if keywords is not None else [],
        "document": document,
    }
