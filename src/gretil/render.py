"""Turn the Units of a text into Markdown blocks."""

import re
import unicodedata
from typing import List

from . import readable
from .ir import (BASE, BC, BO, EMPHASIS, FN_CLOSE, FN_OPEN, HALF, IC, IO, L_MARK, VERSE, OWN_LINE, PAIRS, SCRIPT_TAGS, SCRIPTS,
                 Document, Unit)
from .labels import START_MARK, bare, plain
from .parser import quoting_dash
from .profiles import Profile

CLOSERS = {v[0]: k for k, v in PAIRS.items()}
ZWSP = "\u200b"
VERSE_MAX = 110  # characters: longer source lines are lines of running prose
LONG_BLOCK = 8  # lines: a longer run of verse lines is divided where a stanza ends
# the ends of stanzas that the shared rule does not know: passages marked with "*" and sūtra numbers in single dandas
FURTHER_ENDS = re.compile(r"(?://|\|\||॥)\s*[\d.,]+\*\d+\s*(?://|\|\||॥)\s*$|[|/।]\s*\d+(?:[.,]\d+)+\s*[|/।]\s*$")


class Renderer:
    def __init__(self, doc: Document, profile: Profile):
        self.doc = doc
        self.profile = profile
        self.order: List[int] = []
        self.joins = 0  # manuscript lines joined with a space
        self.separators = 0  # zero-width spaces between bold and italic marks
        self.hyphen_joins = 0
        hyphenated = words = 0
        for u in doc.units[:: max(1, len(doc.units) // 2000)]:
            for line in u.lines:
                tokens = line.split()
                words += len(tokens)
                hyphenated += sum(1 for t in tokens if re.search(r"[^\W\d_]-[^\W\d_]", t))
        # In texts that hyphenate compounds throughout, a hyphen at a line end belongs to the compound.
        self.keep_hyphens = words > 200 and hyphenated / words > 0.08

    # -- inline -----------------------------------------------------------------------------------------------------

    def markdown(self, text: str) -> str:
        """Escape source text and write the converter's own marks as Markdown."""
        text = text.replace(START_MARK, "").replace(OWN_LINE, "").replace(L_MARK, "").replace(HALF, "").replace(VERSE, "")
        text = re.sub(r"\s+", " ", text).strip()
        # a footnote reference stands after the word, not inside it
        previous = None
        while previous != text:
            previous = text
            text = re.sub(rf"({FN_OPEN}.{FN_CLOSE})((?:[^\s.,;:|/!?()\[\]{{}}\"'{FN_OPEN}{EMPHASIS}{SCRIPTS}।॥<>=*-]|-(?=\w))+)",
                          r"\2\1", text)
        if BO in text and IO in text:
            text = self.flat_emphasis(text)
        else:
            text = fix_emphasis(text)
        text = readable.escape(text)
        text = text.replace("://", "\\://")  # no automatic links
        text = re.sub(r"(?<![\w/])www\.", r"www\\.", text)
        text = re.sub(r"(?<=[\w.+-])@(?=[\w-]+\.\w)", r"\\@", text)
        for opener, (closer, mark) in PAIRS.items():
            text = text.replace(opener, mark).replace(closer, mark)
        for token, tag in SCRIPT_TAGS.items():
            text = text.replace(token, tag)
        text = text.replace("<sup></sup>", "").replace("<sub></sub>", "")

        def ref(m):
            k = ord(m.group(1)) - BASE
            if k >= len(self.doc.notes) or not self.doc.notes[k].units:
                return ""
            self.order.append(k)
            return f"[^{len(self.order)}]"

        return re.sub(f"{FN_OPEN}(.){FN_CLOSE}", ref, text)

    def flat_emphasis(self, text: str) -> str:
        """Bold and italic together: each passage with one combination of the two gets its own marks (`*`, `**` or
        `***`), never nested. `marked` misreads nested marks that meet inside a word. Where two such passages touch,
        a zero-width space (invisible; counted) keeps their asterisks apart."""
        bold = italic = False
        runs: List[list] = []  # [text, 0 plain / 1 italic / 2 bold / 3 both]
        cells = []
        for token in re.findall(f"{FN_OPEN}.{FN_CLOSE}|.", text, flags=re.S):
            if token in (BO, BC):
                bold = token == BO
            elif token in (IO, IC):
                italic = token == IO
            else:
                cells.append([token, 2 * bold + italic])
        i = 0
        while i < len(cells):  # a space belongs to a passage only if both its neighbours do
            if cells[i][0].isspace():
                j = i
                while j < len(cells) and cells[j][0].isspace():
                    j += 1
                left = cells[i - 1][1] if i else 0
                right = cells[j][1] if j < len(cells) else 0
                for cell in cells[i:j]:
                    cell[1] = left if left == right else 0
                i = j
            else:
                i += 1
        for token, flag in cells:
            if runs and runs[-1][1] == flag:
                runs[-1][0] += token
            else:
                runs.append([token, flag])
        out, joined = [], False
        for k, (body, flag) in enumerate(runs):
            if not flag:
                out.append(body)
                joined = False
                continue
            previous = runs[k - 1] if k else ["", 0]
            following = runs[k + 1] if k + 1 < len(runs) else ["", 0]
            before, after = previous[0][-1:], following[0][:1]
            head = body[: len(body) - len(body.lstrip())]
            tail = body[len(body.rstrip()) :]
            body = body.strip()
            before = head[-1:] or before
            after = tail[:1] or after
            # punctuation at the edge of a passage, touching a letter outside it, moves outside
            while body and punct(body[0]) and body[0] != FN_OPEN and before and not before.isspace() and (
                    not punct(before) or previous[1]):
                head, before, body = head + body[0], body[0], body[1:]
                space = body[: len(body) - len(body.lstrip())]
                if space:
                    head, before, body = head + space, " ", body.lstrip()
            while body and punct(body[-1]) and body[-1] != FN_CLOSE and after and not after.isspace() and (
                    not punct(after) or following[1]):
                tail, after, body = body[-1] + tail, body[-1], body[:-1]
                space = body[len(body.rstrip()) :]
                if space:
                    tail, after, body = space + tail, " ", body.rstrip()
            out.append(head)
            if body:
                if joined and not head:
                    out.append(ZWSP)
                    self.separators += 1
                opening = (BO if flag & 2 else "") + (IO if flag & 1 else "")
                closing = (IC if flag & 1 else "") + (BC if flag & 2 else "")
                out.append(opening + body + closing)
                joined = not tail
            else:
                joined = False
            out.append(tail)
        return "".join(out)

    def verse(self, lines: List[str]) -> str:
        return readable.verse([self.markdown(x) for x in balance(lines) if plain(x).strip() or FN_OPEN in x])

    # -- blocks -----------------------------------------------------------------------------------------------------

    def join(self, lines: List[str]) -> str:
        lines = [x.strip() for x in lines if x.strip()]
        # a dash before a quotation does not divide a word: the line break after it stays a space
        pieces: List[str] = []
        for line in lines:
            if pieces and re.search(r"-$", pieces[-1]) and quoting_dash(plain(pieces[-1])[:-1], plain(line)):
                pieces[-1] = f"{pieces[-1]} {line}"
            else:
                pieces.append(line)
        lines = pieces
        if self.keep_hyphens:
            text = ""
            for line in lines:
                if text and re.search(r"[^\W\d_]-$", text) and re.match(r"[^\W\d_]", line):
                    text += line
                    self.hyphen_joins += 1
                else:
                    text = f"{text} {line}".strip()
            return text
        if self.profile.mode == "join":
            for a, b in zip(lines, lines[1:]):
                if re.search(r"[^\W\d_]-$", a) and re.match(r"[^\W\d_]", b):
                    self.hyphen_joins += 1
                else:
                    self.joins += 1
        return readable.join_wrapped(lines)

    def prose(self, lines: List[str]) -> List[str]:
        text = self.join(lines)
        parts = []
        for part in readable.paragraphs(text):
            if len(part) > 2 * readable.PARAGRAPH_LIMIT:
                parts.extend(sentences(part))
            else:
                parts.append(part)
        return [self.markdown(x) for x in balance(parts) if x.strip()]

    def paragraph_unit(self, lines: List[str], line_numbered: bool = False) -> List[str]:
        """The source lines of a paragraph: running prose is joined, verse and listed lines keep their own lines."""
        if self.profile.mode == "lines" or is_list(lines):
            return [self.verse(lines[i : i + 20]) for i in range(0, len(lines), 20)]
        if self.profile.mode == "stanza" or any(VERSE in x for x in lines):
            return [self.verse(x.split("\n")) for x in grouped(lines)]
        if self.profile.mode == "join" and line_numbered:
            sections: List[List[str]] = [[]]
            for line in lines:
                if line.startswith(START_MARK) and sections[-1]:
                    sections.append([])
                sections[-1].append(line)
            return [block for section in sections for block in self.prose(section)]
        blocks: List[str] = []
        running: List[str] = []
        segment: List[str] = []
        own: List[str] = []

        def end_prose():
            if running:
                blocks.extend(self.prose(running))
                running.clear()

        def end_segment():
            if segment:
                if is_verse(segment):
                    end_prose()
                    blocks.append(self.verse(segment))
                else:
                    running.extend(segment)
                segment.clear()

        def end_own():
            if own:
                blocks.append(self.verse(own))
                own.clear()

        for line in lines:
            text = bare(line)
            # speaker lines, "%" comment lines and rows of figures are lines of their own
            if line.startswith(OWN_LINE) or text.startswith("%") or re.fullmatch(r"[\d .,/|+\-]+ [\d .,/|+\-]+", text):
                end_segment()
                end_prose()
                own.append(line)
                continue
            end_own()
            if line.startswith(START_MARK):
                end_segment()
                end_prose()
            segment.append(line)
            if ends_stanza(line):
                end_segment()
        end_segment()
        end_prose()
        end_own()
        return blocks

    def blocks(self, units: List[Unit]) -> List[str]:
        out: List[str] = []
        loose: List[str] = []  # verse lines outside a stanza

        def end_loose():
            group: List[str] = []
            long = len(loose) > LONG_BLOCK  # such as a list of sūtras, each closed by its number in single dandas
            for line in loose:
                group.append(line)
                if ends_stanza(line, further=long):
                    out.append(self.verse(group))
                    group = []
            if group:
                out.append(self.verse(group))
            loose.clear()

        for u in units:
            if u.kind == "line":
                loose.extend(u.lines)
                continue
            end_loose()
            if u.kind == "head":
                text = " ".join(u.lines)
                text = re.sub(f"[{EMPHASIS}]", "", text)
                text = self.markdown(text)
                text = re.sub(r"(#+)$", lambda m: "\\#" * len(m.group(1)), text)
                if text:
                    out.append("#" * u.level + " " + text)
            elif u.kind == "verse":
                if len(u.lines) > LONG_BLOCK:
                    group = []
                    for line in u.lines:
                        group.append(line)
                        if ends_stanza(line, further=True):
                            out.append(self.verse(group))
                            group = []
                    if group:
                        out.append(self.verse(group))
                else:
                    out.append(self.verse(u.lines))
            elif u.kind == "lines":
                out.extend(self.verse(u.lines[i : i + 20]) for i in range(0, len(u.lines), 20))
            else:
                out.extend(self.paragraph_unit(u.lines, u.line_numbered))
        end_loose()
        return [b for b in out if b.strip()]

    def footnotes(self) -> List[str]:
        out = []
        i = 0
        while i < len(self.order):
            body = "\n\n".join(self.blocks(self.doc.notes[self.order[i]].units))
            body = re.sub(r"(?m)^#{1,6} ", "", body)
            first, *rest = body.split("\n")
            i += 1
            out.append("\n".join([f"[^{i}]: {first}"] + [f"    {x}" if x else "" for x in rest]))
        return out

    def render(self) -> List[str]:
        return self.blocks(self.doc.units) + self.footnotes()


def ends_stanza(line: str, further: bool = False) -> bool:
    """Whether a verse line closes its stanza; `further` also knows the ends that the shared rule does not."""
    if HALF in line:
        return False
    text = bare(line)
    return readable.ends_stanza(text) or bool(further and FURTHER_ENDS.search(text))


def grouped(lines: List[str]) -> List[str]:
    """Lines cut into stanzas after each line that closes with a double danda and number."""
    result, current = [], []
    for line in lines:
        current.append(line)
        if ends_stanza(line, further=True):
            result.append("\n".join(current))
            current = []
    if current:
        result.append("\n".join(current))
    return result


def is_verse(lines: List[str]) -> bool:
    """Whether the source lines of a stanza closed by a double danda are verse lines, not wrapped prose."""
    texts = [bare(x) for x in lines]
    if not 2 <= len(texts) <= 8 or not ends_stanza(lines[-1]):
        return False
    lengths = [len(x) for x in texts]
    longest = 2 * VERSE_MAX if any(L_MARK in x for x in lines) else VERSE_MAX  # tagged verse lines may be long
    if max(lengths) > longest or min(lengths) < 8 or max(lengths) > 2.2 * min(lengths):
        return False
    return all(re.search(r"(\||/|।|॥|[;,&])$", x) for x in texts[:-1])


def is_list(lines: List[str]) -> bool:
    """A table of contents, index or other list: short lines, nearly all beginning or ending with a figure."""
    texts = [bare(x) for x in lines]
    if len(texts) < 5 or sum(map(len, texts)) > 70 * len(texts):
        return False
    return sum(1 for x in texts if re.match(r"\d", x) or re.search(r"\d$", x)) >= 0.8 * len(texts)


def sentences(text: str) -> List[str]:
    """Break very long prose that has no dandas after a full stop or similar."""
    result, current = [], ""
    for piece in re.split(r"(?<=[.;?!|।/])(?<!\d\.)\s+(?![\d|।/)\]])", text):
        current = f"{current} {piece}" if current else piece
        if len(current) >= readable.PARAGRAPH_TARGET:
            result.append(current)
            current = ""
    if current:
        result.append(current)
    return result


def balance(lines: List[str]) -> List[str]:
    """Close emphasis at the end of each line or paragraph and open it again on the next."""
    stack: List[str] = []
    out = []
    for line in lines:
        prefix = "".join(stack)
        head = ""
        if prefix and line.startswith((START_MARK, OWN_LINE)):
            head, line = line[0], line[1:]
        for c in line:
            if c in PAIRS:
                stack.append(c)
            elif c in CLOSERS:
                if CLOSERS[c] in stack:
                    del stack[len(stack) - 1 - stack[::-1].index(CLOSERS[c])]
                else:
                    prefix += CLOSERS[c]
        out.append(head + prefix + line + "".join(PAIRS[c][0] for c in reversed(stack)))
    return out


def punct(c: str) -> bool:
    return bool(c) and (c in (FN_OPEN, FN_CLOSE) or unicodedata.category(c)[0] in "PS")


def fix_emphasis(text: str) -> str:
    """Place emphasis marks where Markdown reads them: against non-space characters, and not between a letter and
    punctuation."""
    previous = None
    for _ in range(4):  # moving one kind of mark can leave a space inside another
        if previous == text or not any(c in text for c in EMPHASIS):
            break
        previous = text
        for opener, (closer, _mark) in PAIRS.items():
            text = re.sub(f"{opener}( *){closer}", r"\1", text)
        text = place_emphasis(text)
    return text


def place_emphasis(text: str) -> str:
    for opener, (closer, _) in PAIRS.items():
        # nested or repeated marks of one kind collapse into one pair
        depth, chars = 0, []
        for c in text:
            if c == opener:
                depth += 1
                if depth > 1:
                    continue
            elif c == closer:
                if depth == 0:
                    continue
                depth -= 1
                if depth:
                    continue
            chars.append(c)
        text = "".join(chars)
        text = re.sub(f"{closer}( ?){opener}", r"\1", text)
        out = []
        pos = 0
        for m in re.finditer(f"{opener}([^{closer}]*){closer}", text):
            a, b = m.start(1), m.end(1)
            while True:
                old = (a, b)
                while a < b and text[a] == " ":
                    a += 1
                while b > a and text[b - 1] == " ":
                    b -= 1
                before = text[: m.start()] + text[m.start(1) : a]
                before = re.sub(f"[{EMPHASIS}]", "", before)[-1:]
                after = text[b : m.end(1)] + text[m.end() :]
                after = re.sub(f"[{EMPHASIS}]", "", after)[:1]
                if a < b and punct(text[a]) and before and not before.isspace() and not punct(before):
                    a += 1
                if b > a and punct(text[b - 1]) and after and not after.isspace() and not punct(after):
                    b -= 1
                if (a, b) == old:
                    break
            inner = text[a:b]
            if not re.sub(f"[{EMPHASIS}\\s]|{FN_OPEN}.{FN_CLOSE}", "", inner):
                a = b = m.end(1)
                out.append(text[pos : m.start()] + text[m.start(1) : m.end(1)])
            else:
                out.append(text[pos : m.start()] + text[m.start(1) : a] + opener + inner + closer + text[b : m.end(1)])
            pos = m.end()
        text = "".join(out) + text[pos:]
    return text
