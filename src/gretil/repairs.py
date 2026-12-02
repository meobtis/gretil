"""Repairs to the text of a TEI source, made before it is read: damaged characters and markup typed into the text.

Which text gets which repair is set in profiles.py:

  chars     (pattern, replacement): characters that an old encoding damaged
  drop      patterns of markup that is not text (separator lines, pāda markers, converter messages)
  at_notes  "@ a remark @@": the remark becomes a footnote
  tex       TeX typed into the text: apparatus commands become footnotes, other commands plain words
  comments  "%" comments: "inline" (from the sign to the end of the line) or "rubric" (a whole line, whose footnote
            goes to the paragraph that follows)
  bhela     the variant, interpolation and omission signs and sandhi digits of a text coded for linguistic analysis

A repair works on the text of a whole region (the text element, or an analysis note), so that a sign opened in one
element and closed in another is found. Everything taken out or put in is recorded in the ledger, and a footnote is
left in the text as a placeholder that parser.py turns into a footnote reference.
"""

import re
from typing import Callable, List, Optional, Tuple

from .ir import ledger

NOTE_OPEN, NOTE_CLOSE = "\ue500", "\ue501"
NOTE_RE = re.compile(f"{NOTE_OPEN}(.){NOTE_CLOSE}")

Edit = Tuple[int, int, str, Optional[str]]  # start, end, replacement, footnote


class Notes:
    def __init__(self):
        self.bodies: List[str] = []

    def mark(self, body: str) -> str:
        body = " ".join(self.expand(body).split())
        self.bodies.append(body)
        return NOTE_OPEN + chr(0x100000 + len(self.bodies) - 1) + NOTE_CLOSE

    def expand(self, text: str) -> str:
        """A footnote inside another footnote stands in brackets."""
        return NOTE_RE.sub(lambda m: f"[{self.bodies[ord(m.group(1)) - 0x100000]}]", text)


class Region:
    """The text of an element as one string, editable although it is spread over elements and their tails."""

    def __init__(self, element, skip: Callable):
        self.chunks: List[tuple] = []

        def walk(el):
            if not isinstance(el.tag, str):
                return
            self.chunks.append((el, "text"))
            for child in el:
                if not skip(child):
                    walk(child)
                self.chunks.append((child, "tail"))

        walk(element)

    def text(self) -> str:
        return "".join(getattr(el, name) or "" for el, name in self.chunks)

    def apply(self, edits: List[Edit], notes: Notes, rule: str):
        if not edits:
            return
        source = self.text()
        done = []
        at = 0
        for a, b, new, note in sorted(edits, key=lambda e: (e[0], e[1])):
            if a < at:
                continue  # overlaps an earlier edit
            added = new
            if note is not None:
                mark = notes.mark(note)
                new += mark
                added += " " + notes.bodies[-1]
            ledger.remove(rule, notes.expand(source[a:b]))
            ledger.add(rule, NOTE_RE.sub("", added))
            done.append((a, b, new))
            at = b
        offset = 0
        pending = list(done)
        skip_to = 0
        for el, name in self.chunks:
            value = getattr(el, name) or ""
            start, end = offset, offset + len(value)
            offset = end
            if not value:
                continue
            out, pos = [], max(start, skip_to)
            while pending and pending[0][0] < end:
                a, b, new = pending.pop(0)
                out.append(source[pos:a] + new)
                pos = skip_to = b
                if b >= end:
                    break
            if pos < end:
                out.append(source[pos:end])
            setattr(el, name, "".join(out))
        if pending:  # a footnote placed after the last of the text
            el, name = self.chunks[-1]
            setattr(el, name, (getattr(el, name) or "") + "".join(new for _, _, new in pending))


def replace(pattern: str, repl, text: str) -> List[Edit]:
    out = []
    for m in re.finditer(pattern, text):
        new = repl(m) if callable(repl) else m.expand(repl)
        if new != m.group(0):
            out.append((m.start(), m.end(), new, None))
    return out


# -- TeX ----------------------------------------------------------------------------------------------------------------

TEX_NOTES = ("var", "com", "footnote", "testim")
TEX_UNWRAP = ("pratika", "quote", "agama", "cit", "dhatu")
TEX_WORDS = {
    "lem": "]", "ed": "ed.", "em": "em.", "conj": "conj.", "corr": "corr.", "cod": "cod.", "cf": "cf.", "Cf": "Cf.",
    "ill": "[ill.]", "gap": "[gap]", "lac": "[lacuna]", "lacuna": "[lacuna]", "ldots": "…", "devdot": "·",
    "crux": "†", "rarr": "→", "rr": "ṝ", "thinspace": " ", "rm": "", "newpartvs": "", "newverse": "",
    "unmetrical": "[unmetrical]", "dittography": "(dittography)", "hybrid": "(hybrid)", "omitted": "om.",
}
MACRON = {"a": "ā", "A": "Ā", "i": "ī", "I": "Ī", "u": "ū", "U": "Ū"}
TEX_MACRO = re.compile(r"\\leṃ|\\=\{?([A-Za-z])\}?|\\hspace\{[^{}]*\}|\\([A-Za-z]+)\*?|\\(\n|.)")


def closing_brace(text: str, opened: int) -> Optional[int]:
    depth = 0
    for i in range(opened, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if not depth:
                return i
    return None


def tex_words(text: str) -> str:
    """TeX commands written as the words or signs they stand for."""
    out: List[str] = []
    pos = 0
    for m in TEX_MACRO.finditer(text):
        out.append(text[pos : m.start()])
        pos = m.end()
        token = m.group(0)
        if token == "\\leṃ":
            word = "]"
        elif m.group(1):
            word = MACRON.get(m.group(1), m.group(1))
        elif token.startswith("\\hspace{"):
            word = " "
        elif m.group(2):
            word = TEX_WORDS.get(m.group(2), m.group(2))
            before = "".join(out)[-1:]
            if word[:1].isalnum() and before.isalnum() and out and not out[-1].endswith(before + " "):
                if re.search(r"\\[A-Za-z]+\*?$", text[: m.start()]):  # two commands in a row: keep the words apart
                    word = " " + word
        else:
            word = {" ": " ", "/": "", "\n": "\n"}.get(m.group(3), m.group(3))
        out.append(word)
    out.append(text[pos:])
    return "".join(out)


def tex_inner(text: str) -> str:
    """The argument of a command, with the commands inside it resolved."""
    names = "|".join(TEX_NOTES + TEX_UNWRAP + ("marginpar",))
    while True:
        m = re.search(rf"\\({names})\{{", text)
        end = closing_brace(text, m.end() - 1) if m else None
        if end is None:
            return tex_words(text)
        body = text[m.end() : end]
        name = m.group(1)
        if name == "marginpar":
            new = ""
        elif name in TEX_NOTES:
            new = f" [{'testim. ' if name == 'testim' else ''}{body}]"
        else:
            new = ("√" if name == "dhatu" else "") + body
        text = text[: m.start()] + new + text[end + 1 :]


def tex_edits(text: str) -> List[Edit]:
    edits: List[Edit] = []
    taken = 0
    names = "|".join(TEX_NOTES + TEX_UNWRAP + ("marginpar",))
    # folio references and TeX maths mode first: they may hold commands
    pattern = re.compile(
        rf"(?P<folio>\[{{1,2}}\\?fol\.? ?\d+\\?[rv]\d*\]{{1,2}})|\$\{{(?P<math>[^$]*)\}}\$|\\(?P<name>{names})\{{"
    )
    for m in pattern.finditer(text):
        if m.start() < taken:
            continue
        note = None
        if m.group("folio"):
            new, end = "", m.end()
        elif m.group("math") is not None:
            new, end = tex_inner(m.group("math")), m.end()
        else:
            close = closing_brace(text, m.end() - 1)
            if close is None:
                continue
            body, end, name = text[m.end() : close], close + 1, m.group("name")
            new = ""
            if name in TEX_NOTES:
                note = ("testim. " if name == "testim" else "") + tex_inner(body)
            elif name != "marginpar":  # \marginpar holds the printed edition's page number
                new = ("√" if name == "dhatu" else "") + tex_inner(body)
        edits.append((m.start(), end, new, note))
        taken = end
    # the commands outside those
    run = re.compile(r"(?:\\leṃ|\\=\{?[A-Za-z]\}?|\\hspace\{[^{}]*\}|\\[A-Za-z]+\*?|\\(?:\n|.))+")
    for m in run.finditer(text):
        if not any(a < m.end() and m.start() < b for a, b, _, _ in edits):
            new = tex_words(m.group(0))
            if new[:1].isalnum() and m.start() and text[m.start() - 1].isalnum():
                new = " " + new
            edits.append((m.start(), m.end(), new, None))
    return edits


# -- "%" comments ---------------------------------------------------------------------------------------------------------


def comment_body(text: str) -> str:
    return text.strip().replace("``", "“").replace("''", "”")


def comment_edits(text: str, kind: str) -> List[Edit]:
    edits: List[Edit] = []
    if kind == "inline":
        for m in re.finditer(r"%+[ \t]*([^\n]*)", text):
            body = comment_body(m.group(1))
            edits.append((m.start(), m.end(), "", body or None))
        return edits
    matches = list(re.finditer(r"(?m)^[ \t]*%[ \t]*([^\n]*)", text))
    waiting: List[str] = []
    for k, m in enumerate(matches):
        edits.append((m.start(), m.end(), "", None))
        waiting.append(comment_body(m.group(1)))
        following = re.compile(r"\s*").match(text, m.end()).end()
        if k + 1 < len(matches) and matches[k + 1].start() <= following:
            continue  # the next line is a rubric too
        edits.append((following, following, "", "; ".join(waiting)))
        waiting = []
    return edits


# -- text coded for linguistic analysis -----------------------------------------------------------------------------------

VARIANT = re.compile(r"\((?![(C])([^()]*?)C(?!\))([^()]*?)\)")


def bhela(region: Region, notes: Notes, analysis: bool):
    region.apply(replace(r"(?<=[^\W\d_])[1-9](?=[^\W\d_])", "", region.text()), notes, "sandhi-digit")
    region.apply(replace(r"X(?=[(a-zāīūṛṝḷśṣṭḍṇñṅ'])", "", region.text()), notes, "interpolation-sign")
    text = region.text()
    edits: List[Edit] = []
    for m in VARIANT.finditer(text):
        if "//" in m.group(0):
            continue
        base, variant = m.group(1), m.group(2)
        space = " " if (base.endswith(" ") or variant.endswith(" ")) else ""
        reading = f"C: {variant.strip() or 'om.'}"
        if analysis:
            edits.append((m.start(), m.end(), f"{base.rstrip()} [{reading}]{space}", None))
        else:
            # the base reading stays; its pieces are edited one by one, so that line breaks inside it are kept
            edits.append((m.start(), m.start() + 1, "", None))
            end_of_base = m.start(1) + len(base.rstrip())
            edits.append((end_of_base, m.end(), space, reading))
    region.apply(edits, notes, "variant")
    text = region.text()
    edits = []
    for m in re.finditer(r"\(\(C|C\)\)|\(C|C\)", text):
        token = m.group(0)
        note = None
        if not analysis and token == "((C":
            note = "omitted in C"
        elif not analysis and token == "(C":
            note = "interpolation from C"
        edits.append((m.start(), m.end(), "", note))
    region.apply(edits, notes, "variant-sign")


# -- all repairs of one text ------------------------------------------------------------------------------------------------


def is_analysis(el) -> bool:
    return isinstance(el.tag, str) and el.tag.endswith("}note") and el.get("type") == "analysis"


def repair(body, profile) -> List[str]:
    """Repair the <text> element in place; returns the bodies of the footnotes that the placeholders stand for."""
    notes = Notes()
    if not (profile.chars or profile.drop or profile.at_notes or profile.tex or profile.comments or profile.bhela):
        return notes.bodies
    regions = [(Region(body, is_analysis), False)]
    regions += [(Region(el, lambda _: False), True) for el in body.iter() if is_analysis(el)]
    for region, analysis in regions:
        for pattern, repl in profile.chars:
            region.apply(replace(pattern, repl, region.text()), notes, "character")
        for pattern in profile.drop:
            region.apply(replace(pattern, "", region.text()), notes, "markup")
        if profile.at_notes:
            text = region.text()
            region.apply([(m.start(), m.end(), "", m.group(1)) for m in
                          re.finditer(r"@(?!@)([^@]*)@@", text)], notes, "remark")
        if profile.tex:
            region.apply(tex_edits(region.text()), notes, "tex")
        if profile.comments:
            region.apply(comment_edits(region.text(), profile.comments), notes, "comment")
        if profile.bhela:
            bhela(region, notes, analysis)
    return notes.bodies
