"""The intermediate form between the source (TEI or legacy HTML) and the Markdown.

A text is a list of Units. Their strings are plain source text carrying a few private-use marks (emphasis, footnote
references, reference labels) that are turned into Markdown only after the source text has been escaped.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import List, Optional

BO, BC, IO, IC, SO, SC = "", "", "", "", "", ""
EMPHASIS = BO + BC + IO + IC + SO + SC
PAIRS = {BO: (BC, "**"), IO: (IC, "*"), SO: (SC, "~~")}
# superscript and subscript (note numbers and sigla that must not run into the word)
PO, PC, BSO, BSC = "\ue006", "\ue007", "\ue008", "\ue009"
SCRIPTS = PO + PC + BSO + BSC
SCRIPT_TAGS = {PO: "<sup>", PC: "</sup>", BSO: "<sub>", BSC: "</sub>"}
FN_OPEN, FN_CLOSE = "", ""  # footnote reference: FN_OPEN, chr(BASE + n), FN_CLOSE
LB_OPEN, LB_CLOSE = "", ""  # reference label, resolved by labels.resolve
OWN_LINE = ""  # a line that must stay a line of its own (speaker)
HALF = "\ue303"  # a line whose repeated number was taken off: it does not end its verse
VERSE = "\ue304"  # stands where the source marks a pāda: the lines of the paragraph are lines of verse
L_MARK = "\ue302"  # a source line inside running prose that the source tags as a verse line
BASE = 0xF0000

MARKS_RE = f"[{EMPHASIS}{SCRIPTS}{L_MARK}{HALF}{VERSE}]|{FN_OPEN}.{FN_CLOSE}|{OWN_LINE}"


@dataclass
class Unit:
    kind: str  # head, verse, prose, lines, line (a verse line outside a stanza)
    lines: List[str] = field(default_factory=list)
    level: int = 2
    number: Optional[str] = None  # number carried only by xml:id / n
    line_numbers: List[Optional[str]] = field(default_factory=list)
    refs: List[str] = field(default_factory=list)  # ids that notes may point to
    labelled: bool = False
    line_numbered: bool = False  # line numbers were taken off these lines: manuscript or edition lines


@dataclass
class Note:
    units: List[Unit]
    target: Optional[str] = None


@dataclass
class Document:
    units: List[Unit] = field(default_factory=list)
    notes: List[Note] = field(default_factory=list)

    def ref(self, units: List[Unit], target: Optional[str] = None) -> str:
        self.notes.append(Note(units, target))
        return FN_OPEN + chr(BASE + len(self.notes) - 1) + FN_CLOSE


class Ledger:
    """Everything the converter takes out of, or adds to, the source text, by rule (used to verify a conversion)."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.removed = defaultdict(list)
        self.added = defaultdict(list)

    def remove(self, rule: str, text: str):
        if text:
            self.removed[rule].append(text)

    def add(self, rule: str, text: str):
        if text:
            self.added[rule].append(text)


ledger = Ledger()
