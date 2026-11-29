"""Take line, page and folio references out of the Units of a text and keep its section and verse numbers once."""

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import List, Optional

from .ir import BASE, EMPHASIS, LB_CLOSE, LB_OPEN, MARKS_RE, OWN_LINE, Document, Unit, ledger
from .profiles import GENERIC_REMOVE, Profile

START_MARK = "\ue301"  # a kept section number at the start of a line: the line opens a paragraph

PREFIX = r"(?:(?:[IVX]+|Mang|Maṅg|Bhū|Pāt|Śai|NP|Pāc|SA|AŚ|Pār|Pāy|Praśasti|Schluss|Anīy|Gpr|[A-DOM])[.,_])*"
PART = r"(?:(?:Mang|[IVX]+|[A-D])(?![^\W\d_])|[\[{*(]?\d+[\])}*]?)"
NUM = rf"{PREFIX}[\[{{*]?\d+[\]}}*]?(?:(?:[.,:\-/]|_(?=[\[*]?\d)){PART})*\**"
PADA = r"(?P<pada>(?:[a-z]{1,2}|ḥ)(?![^\W\d_]|[.,:]\d))?"
DANDA = r"(?://|\|\||॥|\||/)"
MARK = re.compile(MARKS_RE + "|" + LB_OPEN + "." + LB_CLOSE)


@dataclass
class Label:
    sig: str
    num: str
    kind: str  # end, start, tail
    pada: bool = False
    pre: Optional[str] = None
    post: Optional[str] = None


def view(line: str):
    """The line without marks, and for each of its characters the position in the line."""
    chars, index, i = [], [], 0
    for m in MARK.finditer(line):
        for j in range(i, m.start()):
            chars.append(line[j])
            index.append(j)
        i = m.end()
    for j in range(i, len(line)):
        chars.append(line[j])
        index.append(j)
    return "".join(chars), index


def plain(line: str) -> str:
    return MARK.sub("", line)


def cut(line: str, pattern: re.Pattern, rule: str) -> str:
    """Remove every match; a reference standing inside a word leaves the word joined."""
    for _ in range(50000):
        text, index = view(line)
        m = pattern.search(text)
        if not m or m.start() == m.end():
            break
        a, b = index[m.start()], index[m.end() - 1] + 1
        ledger.remove(rule, m.group(0))
        kept = "".join(x.group(0) for x in MARK.finditer(line[a:b]))
        left, right = line[:a], line[b:]
        if (not left or left[-1].isspace()) and (not right or right[0].isspace()):
            right = right.lstrip()
            if not right:
                left = left.rstrip()
        line = left + kept + right
    return line.strip()


class Labeller:
    def __init__(self, doc: Document, profile: Profile):
        self.doc = doc
        self.profile = profile
        self.labels: List[Label] = []
        self.section = None
        self.removals = [re.compile(p) for p in profile.remove + GENERIC_REMOVE]
        self.page = None
        if profile.page:
            one = "(?:" + "|".join(profile.page) + ")"
            inside = rf"[(\[{{]\s*{one}(?:\s*[,;]\s*{one})*\s*[)\]}}]"
            self.page = re.compile(inside)
            self.page_line = re.compile(rf"^\s*{one}\s*$")
        paged = [re.escape(s) for s in self.paged_sigla()]
        self.paged = re.compile(rf"(?<![\w\-])(?:{'|'.join(paged)})[_ ]?\d+(?:[rv]\d+)?") if paged else None
        self.start = re.compile("^(?:" + "|".join(profile.start) + ")") if profile.start else None
        self.sub = [(re.compile(p), r) for p, r in profile.sub]
        self.tail = [re.compile(p) for p in profile.tail]
        self.line_end = [re.compile(p) for p in profile.line_end]
        self.echo = re.compile(profile.echo) if profile.echo else None
        self.sections = [re.compile(p) for p in profile.section]
        sigs = sorted(profile.own, key=len, reverse=True)
        self.own = (
            re.compile(rf"(?<![^\W_])(?P<sig>{'|'.join(map(re.escape, sigs))})(?:_{{1,2}}|(?=\d))(?P<num>{NUM}){PADA}")
            if sigs else None
        )

    def paged_sigla(self):
        from .sigla import PAGED

        return PAGED.get(self.profile.file_id, "").split()

    # -- one source line --------------------------------------------------------------------------------------------

    def clean(self, line: str) -> str:
        """Remove page, folio and line references."""
        for pattern in self.removals:
            line = cut(line, pattern, "reference")
        if self.page:
            line = cut(line, self.page, "page")
            if self.page_line.match(plain(line)):
                line = cut(line, self.page_line, "page")
        if self.paged:
            line = cut(line, self.paged, "page")
        if self.start:
            line = cut(line, self.start, "line-number")
        for pattern, repl in self.sub:
            lead = re.match(f"^[{EMPHASIS}\\s]*", line).group(0)
            rest = line[len(lead):]

            def record(m, repl=repl):
                new = m.expand(repl)
                ledger.remove("siglum", m.group(0))
                ledger.add("siglum-kept", new)
                return new

            line = lead + pattern.sub(record, rest)
        return line.strip()

    def mark(self, label: Label) -> str:
        self.labels.append(label)
        return LB_OPEN + chr(BASE + len(self.labels) - 1) + LB_CLOSE

    def codes(self, line: str, in_note: bool) -> str:
        for pattern in self.tail:
            m = pattern.search(line)
            if m:
                ledger.remove("line-code", m.group(0))
                ledger.add("kept-number", m.group("num"))
                new = m.group("num") + " " if in_note else self.mark(Label("tail", m.group("num"), "tail", True))
                line = line[: m.start()] + new + line[m.end():]
        for pattern in self.line_end:
            for m in reversed(list(pattern.finditer(line))):
                num = m.group("num")
                ledger.remove("own-code", m.group(0))
                ledger.add("kept-number", num)
                new = " " + (num if in_note else self.mark(Label("line-end", num, "end", True)))
                line = line[: m.start()] + new + line[m.end():]
        if not self.own:
            return line.strip()
        pos = 0
        while True:
            m = self.own.search(line, pos)
            if not m:
                return line.strip()
            a, b = m.start(), m.end()
            sig, num, pada = m.group("sig"), m.group("num"), m.group("pada") or ""
            before, after = plain(line[:a]).rstrip(), plain(line[b:]).lstrip()
            opened = re.search(r"[(\[{]$", before)
            ledger.remove("own-code", m.group(0))
            kind, pre, post = "mid", None, None
            if opened:
                if not before[:-1].strip() and re.match(r"[)\]}]", after):
                    kind = "start"
                    pre, post = opened.group(0), after[0]
            elif not re.sub(r"[-*|/.\s]", "", before) and re.sub(r"[|/.\s]", "", after):
                kind = "start"
            elif not before and not after:
                kind = "start"
            else:
                pm = re.match(DANDA, after)
                rest = after[pm.end():] if pm else after
                trailing = r"(?:\s*(?:\[[^\]]*\]|\([^()]*\)|\{[^}]*\}|[})\]*|/._]))*\s*"
                if re.fullmatch(trailing, rest):
                    kind = "end"
                    post = pm.group(0) if pm else None
            if in_note or kind == "mid":
                new = num + (pada if kind == "mid" else "")
                ledger.add("kept-number", new)
                line = line[:a] + new + line[b:]
                pos = a + len(new)
                continue
            ledger.add("kept-number", num)
            if kind == "end":
                left = line[:a]
                dm = re.search(rf"({DANDA})\s*\.?\s*$", left)
                if dm:
                    pre = dm.group(1)
                    ledger.remove("danda", left[dm.start():])
                    left = left[: dm.start()]
                right = line[b:]
                if post:
                    k = right.find(post)
                    ledger.remove("danda", right[: k + len(post)])
                    right = right[k + len(post):]
                mark = self.mark(Label(sig, num, "end", bool(pada), pre, post))
                line = left.rstrip() + " " + mark + right
                pos = len(left.rstrip()) + 1 + len(mark)
            else:
                if pre:  # the code stands in brackets at the start: they go with it
                    a, b = line.rfind(pre, 0, a), line.find(post, b) + 1
                    ledger.remove("danda", pre + post)
                mark = self.mark(Label(sig, num, "start", bool(pada), pre, post))
                line = line[:a] + mark + line[b:]
                pos = a + len(mark)

    # -- units ------------------------------------------------------------------------------------------------------

    def heading(self, text: str, level: int = 3) -> Unit:
        return Unit("head", [text], level=level)

    def unit(self, u: Unit, in_note: bool) -> List[Unit]:
        if self.profile.verbatim:
            return [u]
        out: List[Unit] = []
        lines: List[str] = []
        nums: List[Optional[str]] = []

        numbered_before = len(ledger.removed["line-number"])

        def emit():
            if lines:
                out.append(Unit(u.kind, list(lines), u.level, u.number, list(nums), u.refs,
                                any(LB_OPEN in x for x in lines),
                                len(ledger.removed["line-number"]) > numbered_before))
                lines.clear()
                nums.clear()

        source = u.lines
        if u.kind in ("prose", "lines"):
            source = [x for line in u.lines for x in line.split("\n")]
        for i, raw in enumerate(source):
            line = raw.strip()
            if not line:
                continue
            echo = self.echo and self.echo.match(plain(line))
            if echo:  # a label line whose number the verse it announces ends with: kept once, at the end
                closing = rf"(?://|\|\|)\s*(?:\w+_)?{re.escape(echo.group('num'))}(?![\d.]*\d)"
                if any(re.search(closing, plain(x)) for x in source if x is not raw):
                    line = cut(line, self.echo, "repeated-number")
            number = u.line_numbers[i] if i < len(u.line_numbers) else None
            if line.startswith(OWN_LINE):
                lines.append(line)
                nums.append(None)
                continue
            line = self.clean(line)
            start = re.match(r"^[_\s]*START\b[\s:]*(.*)$", plain(line))
            if start:
                title = start.group(1)
                for sig in self.profile.own:
                    title = re.sub(rf"(?<![^\W_]){re.escape(sig)}[_ ](?=\S)", "", title)
                title = re.sub(r"[\s:/|]+$", "", title)
                ledger.remove("start-marker", plain(line))
                ledger.add("start-heading", title)
                line = ""
                if title and not in_note:
                    emit()
                    out.append(self.heading(title))
            for pattern in self.sections:
                m = pattern.match(plain(line))
                if m:
                    name = m.group("num").replace("_", " ")
                    line = cut(line, pattern, "section-code")
                    if name != self.section and not in_note:
                        self.section = name
                        ledger.add("section-heading", name)
                        emit()
                        out.append(self.heading(name))
            line = self.codes(line, in_note)
            if plain(line).strip() or LB_OPEN in line:
                lines.append(line)
                nums.append(number)
            elif line:  # nothing but footnote marks left
                if lines:
                    lines[-1] += line
                elif out and out[-1].lines:
                    out[-1].lines[-1] += line
                else:
                    lines.append(line)
                    nums.append(None)
        emit()
        return out

    # -- resolving the labels ---------------------------------------------------------------------------------------

    def resolve(self, units: List[Unit], danda: str):
        """Keep each number once: at the end of its verse, or at the start of its section."""
        where = {}
        order = []
        for u in units:
            for i, line in enumerate(u.lines):
                for m in re.finditer(f"{LB_OPEN}(.){LB_CLOSE}", line):
                    k = ord(m.group(1)) - BASE
                    where[k] = (u, i)
                    order.append(k)
        keep = set(order)
        last = {}
        first = set()  # the first line of each run of tail codes
        for k in order:
            lab = self.labels[k]
            prev = last.get(lab.sig)
            if lab.kind == "tail" and (prev is None or self.labels[prev].num != lab.num):
                first.add(k)
            if prev is not None:
                p = self.labels[prev]
                if p.num == lab.num and p.kind == lab.kind:
                    if lab.kind == "start":
                        keep.discard(k)
                        continue  # the first one stays
                    if lab.pada or p.pada:
                        keep.discard(prev)
            last[lab.sig] = k
        tails = []
        for k in order:
            lab = self.labels[k]
            u, i = where[k]
            if lab.kind == "end":
                if k in keep:
                    d = danda
                    if lab.pre and lab.pre == lab.post:
                        new = f"{lab.pre} {lab.num} {lab.post}"
                    else:
                        new = f"{d} {lab.num} {d}"
                else:
                    ledger.remove("repeated-number", lab.num)
                    new = lab.pre or ""
            elif lab.kind == "start":
                if k in keep:
                    new = START_MARK + (lab.pre or "") + lab.num + (lab.post or "")
                else:
                    ledger.remove("repeated-number", lab.num)
                    new = ""
            else:
                new = ""
                if k in keep:
                    tails.append((lab, u, i))
                else:
                    ledger.remove("repeated-number", lab.num)
            token = LB_OPEN + chr(BASE + k) + LB_CLOSE
            line = u.lines[i]
            at = line.find(token)
            rest = line[at + len(token):]
            if not new and lab.kind == "start":
                stripped = rest.lstrip(" :.")
                ledger.remove("punctuation", rest[: len(rest) - len(stripped)])
                rest = stripped
            u.lines[i] = (line[:at] + new + rest).strip()
        # a verse ends before the line where the next one of its unit begins
        starts = defaultdict(list)
        for k in order:
            if self.labels[k].kind == "tail" and k in first:
                u, i = where[k]
                starts[id(u)].append(i)
        for lab, u, i in tails:
            later = [x for x in starts[id(u)] if x > i]
            j = min(later) - 1 if later else len(u.lines) - 1
            u.lines[j] = append_number(u.lines[j], lab.num, danda)
        for u in units:
            pairs = [(x, u.line_numbers[i] if i < len(u.line_numbers) else None) for i, x in enumerate(u.lines)
                     if x.strip()]
            u.lines = [p[0] for p in pairs]
            u.line_numbers = [p[1] for p in pairs]


def bare(line: str) -> str:
    return plain(line).replace(START_MARK, "").replace(OWN_LINE, "").strip()


def append_number(line: str, number: str, danda: str) -> str:
    end = re.search(rf"({DANDA})$", bare(line))
    if end and end.group(1) in ("//", "||", "॥"):
        return f"{line} {number} {end.group(1)}"
    return f"{line} {danda} {number} {danda}"


VNUM = r"[(\[]?[\d०-९]+(?:[.,:\-*/_][\d०-९]+)*[a-f]?\*?[)\]]?"
END_NUMBER = re.compile(
    rf"(?://|\|\||॥|\||/)\s*{VNUM}\s*(?://|\|\||॥|\||/)?\s*(?:(?:\[[^\]]*\]|\([^()]*\)|\{{[^}}]*\}}|[}})\]*.])\s*)*$"
)


def numbered(lines: List[str], number: str) -> bool:
    """Whether the text of a verse or section already shows its number."""
    texts = [bare(x) for x in lines if x.strip() and not x.startswith(OWN_LINE)]
    if not texts:
        return True
    if any(START_MARK in x for x in lines) or END_NUMBER.search(texts[-1]):
        return True
    parts = re.findall(r"\d+", number)
    full = r"[.,:\-_ /]".join(f"0*{int(p)}" for p in parts)
    joined = " ".join(texts)
    if len(parts) > 1 and re.search(rf"(?<![\d.]){full}(?!\.?\d)", joined):
        return True
    last = int(parts[-1])
    return bool(
        re.search(rf"^\W{{0,6}}(?:\d+[.,])*0*{last}(?!\d)", texts[0])
        or re.search(rf"(?<!\d)0*{last}[a-f]?\W{{0,4}}$", texts[-1])
    )


def restore_numbers(units: List[Unit], danda: str):
    """Write the numbers that the source gives only as xml:id or n, once per verse or section."""
    runs = []  # (number, [(unit, line indexes)])
    for u in units:
        if u.kind == "head":
            continue
        if u.number:
            items = [(u.number, u, list(range(len(u.lines))))]
        else:
            items = []
            for i, n in enumerate(u.line_numbers):
                if i >= len(u.lines) or not n:
                    continue
                if items and items[-1][0] == n:
                    items[-1][2].append(i)
                else:
                    items.append((n, u, [i]))
        for n, unit, idx in items:
            if not idx:
                continue
            if runs and runs[-1][0] == n:
                runs[-1][1].append((unit, idx))
            else:
                runs.append((n, [(unit, idx)]))
    for number, where in runs:
        if any(unit.labelled for unit, _ in where):
            continue
        lines = [unit.lines[i] for unit, idx in where for i in idx]
        if numbered(lines, number):
            continue
        for unit, idx in reversed(where):
            target = next((i for i in reversed(idx) if not unit.lines[i].startswith(OWN_LINE)), None)
            if target is not None:
                unit.lines[target] = append_number(unit.lines[target], number, danda)
                ledger.add("restored-number", number)
                break


def danda_style(units: List[Unit]) -> str:
    counts = {"//": 0, "||": 0, "॥": 0}
    for u in units:
        for line in u.lines:
            for d in counts:
                counts[d] += line.count(d)
    return max(counts, key=counts.get) if any(counts.values()) else "//"


def process(doc: Document, profile: Profile) -> Labeller:
    lab = Labeller(doc, profile)
    units = [x for u in doc.units for x in lab.unit(u, False)]
    for note in doc.notes:
        note.units = [x for u in note.units for x in lab.unit(u, True)]
    danda = danda_style(units)
    lab.resolve(units, danda)
    restore_numbers(units, danda)
    doc.units = [u for u in units if u.lines]
    attach_notes(doc)
    return lab


def attach_notes(doc: Document):
    """Move the reference of a note on a particular verse or paragraph to the end of that verse or paragraph."""
    from .ir import FN_CLOSE, FN_OPEN

    targets = {}
    for u in doc.units:
        for r in u.refs:
            targets[r] = u  # the last unit carrying an id
    moves = {}
    for k, note in enumerate(doc.notes):
        if note.target and note.target in targets:
            moves[FN_OPEN + chr(BASE + k) + FN_CLOSE] = targets[note.target]
    if not moves:
        return
    pattern = re.compile(f"{FN_OPEN}.{FN_CLOSE}")
    for u in doc.units:
        for i, line in enumerate(u.lines):
            if FN_OPEN in line:
                u.lines[i] = pattern.sub(lambda m: "" if m.group(0) in moves else m.group(0), line)
    for token, u in moves.items():
        if u.lines:
            u.lines[-1] += token
    doc.units = [u for u in doc.units if any(x.strip() for x in u.lines)]
