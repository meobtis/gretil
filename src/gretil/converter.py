from collections import Counter, defaultdict
import json
import logging
import multiprocessing
import os
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import yaml
from rich.progress import Progress

from . import readable
from .config import CORRECTIONS_PATH, MANIFEST_PATH, RAW_LEGACY_DIR, RAW_XML_DIR, TEXTS_DIR, UNAVAILABLE_PATH
from .ir import ledger
from .labels import process
from .legacy import parse_legacy_html
from .parser import parse_tei_xml
from .profiles import profile_for
from .render import Renderer
from .selection import select
from .utils import sanitize_filename

logger = logging.getLogger("gretil.converter")

# A folder with more texts than this is split into sub-folders by the first letter of the title.
BUCKET_LIMIT = 60


def page_note(profile):
    """Says whether a note of the source is only a printed page number (such as "Vaidya 12" in bold)."""
    patterns = profile.page + [r"(?:Page|page|p\.|f\.|fol\.) ?\d+[abrv]?"]
    one = "(?:" + "|".join(patterns) + ")"
    whole = re.compile(rf"[(\[]?\s*{one}(?:\s*[,;]\s*{one})*\s*[)\]]?")

    def check(el, text: str) -> bool:
        return not el.get("type") and bool(whole.fullmatch(text))

    return check


def script_of(blocks: List[str]) -> str:
    """The script of most of the text's letters: iast, deva or tibt."""
    sample = "".join(blocks[:: max(1, len(blocks) // 500)])
    counts = {
        "iast": len(re.findall(r"[A-Za-zÀ-ɏḀ-ỿ]", sample)),
        "deva": len(re.findall(r"[ऀ-ॿ]", sample)),
        "tibt": len(re.findall(r"[ༀ-࿿]", sample)),
    }
    return max(counts, key=counts.get)


def bucket_of(title: str) -> str:
    """Sub-folder for a title: its first letter without diacritics (a, b, …), or 0-9 / _ ."""
    folded = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lstrip(" \"'([“‘")
    first = folded[:1].lower()
    if first.isalpha():
        return first
    return "0-9" if first.isdigit() else "_"


def corrected(frontmatter: Dict[str, Any], correction: Dict[str, Any]) -> Dict[str, Any]:
    """The front matter with the corrections that data/corrections.json lists for the text."""
    for key, pairs in correction.get("replace", {}).items():
        for old, new in pairs:
            if old not in str(frontmatter.get(key, "")):
                logger.warning(f"{frontmatter['gretil_id']}: nothing to correct in '{key}': {old!r}")
                continue
            frontmatter[key] = frontmatter[key].replace(old, new)
    for key, value in correction.get("set", {}).items():
        if value == "":
            frontmatter.pop(key, None)
        elif key in frontmatter:
            frontmatter[key] = value
        else:  # a new field goes before the credits
            items = list(frontmatter.items())
            at = next((i for i, (k, _) in enumerate(items) if k in ("contributors", "licence", "keywords")), len(items))
            items.insert(at, (key, value))
            frontmatter = dict(items)
    return frontmatter


def restore_marks(text: str, pairs: List[List[str]], gretil_id: str) -> str:
    """The Markdown with the editorial marks that data/corrections.json lists restored in the text (after the front
    matter). A pair that begins with ḥ matches only where no visarga can stand: after no letter."""
    if not pairs:
        return text
    end = text.index("\n---\n", 4) + 5
    head, body = text[:end], text[end:]
    for old, new in pairs:
        pattern = (r"(?<![^\W\d_])" if old.startswith("ḥ") else "") + re.escape(old)
        body, count = re.subn(pattern, lambda m: new, body)
        for _ in range(count):
            ledger.remove("damaged-mark", "ḥ" * (old.count("ḥ") - new.count("ḥ")))
        if not count:
            logger.warning(f"{gretil_id}: no mark to restore: {old!r}")
    return head + body


def load_corrections() -> Dict[str, Any]:
    if not CORRECTIONS_PATH.exists():
        return {}
    return json.loads(CORRECTIONS_PATH.read_text(encoding="utf-8"))["texts"]


def output_id(entry: Dict[str, Any]) -> str:
    """The GRETIL id of the Markdown file: the entry's own, or that of the work split out of its source file."""
    return entry["part"]["id"] if "part" in entry else entry["id"]


def running(pid: int) -> bool:
    """Whether a process with this id is running."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class IncompleteCacheError(RuntimeError):
    """A full conversion would lose texts, so it does not start."""


def read_front_matter(path: Path) -> Dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not text.startswith("---\n"):
        return {}
    try:
        fm = yaml.safe_load(text[4:].split("\n---\n", 1)[0])
    except yaml.YAMLError as err:
        logger.warning(f"Error parsing frontmatter in {path}: {err}")
        return {}
    return fm if isinstance(fm, dict) else {}


class GRETILConverter:
    """Converts cached GRETIL TEI XML and legacy HTML into clean Markdown, in folders that follow GRETIL's sections."""

    def __init__(self, output_dir: Path = TEXTS_DIR):
        self.output_dir = output_dir
        self.corrections = load_corrections()

    def load_manifest(self) -> List[Dict[str, Any]]:
        if not MANIFEST_PATH.exists():
            raise FileNotFoundError(
                f"Manifest not found at {MANIFEST_PATH}. Run 'gretil index' first."
            )
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    def parse_entry(self, entry: Dict[str, Any], text: bool = True) -> Optional[Dict[str, Any]]:
        """A cached text: its header metadata and, if `text` is set, its Units (see ir.py)."""
        file_id = entry["id"]
        is_tei = entry.get("file_type", "tei_xml") == "tei_xml"
        path = RAW_XML_DIR / f"{file_id}.xml" if is_tei else RAW_LEGACY_DIR / f"{file_id}.htm"
        if not path.exists():
            return None
        profile = profile_for(file_id)
        if is_tei:
            parsed = parse_tei_xml(path.read_bytes(), page_note(profile), text, profile)
        else:
            parsed = parse_legacy_html(path.read_text(encoding="utf-8", errors="ignore"), profile.file_id)
            # The legacy parser does not know the section; the manifest does.
            parsed["keywords"] = ["Sanskrit -- " + entry["section"].replace(" / ", " -- ")]
        parsed["title"] = parsed["title"].lstrip("% ").strip() or entry.get("catalog_title", file_id)  # legacy titles can start "% "
        file_title = parsed["title"]
        correction = self.corrections.get(file_id, {}).get("set", {})
        parsed["title"] = correction.get("title") or profile.title or parsed["title"]
        # a title put right does not rename the file, as others link to it; a further file of an entry takes its own
        parsed["file_title"] = parsed["title"] if entry.get("further_file") else file_title
        for pattern, repl in profile.chars:  # damaged characters in the header too
            parsed["source_bibl"] = re.sub(pattern, repl, parsed["source_bibl"])
            parsed["contributors"] = [re.sub(pattern, repl, x) for x in parsed["contributors"]]
        return parsed

    def render(self, entry: Dict[str, Any], parsed: Dict[str, Any]) -> Tuple[str, Renderer]:
        """The Markdown file of one text."""
        profile = profile_for(entry["id"])
        document = parsed["document"]
        process(document, profile)
        renderer = Renderer(document, profile)
        blocks = renderer.render()
        title = parsed["title"]
        if "part" in entry:
            title, blocks = entry["part"]["title"], self.part_of(entry, blocks)
        front = self.front_matter(entry, dict(parsed, title=title), script_of(blocks))
        text = readable.document(front, title, blocks)
        # NFC, and no single space left at the end of a line (two spaces are a line break)
        text = re.sub(r"(?<=[^ \n]) (?=\n)", "", unicodedata.normalize("NFC", text))
        text = restore_marks(text, self.corrections.get(entry["id"], {}).get("marks", []), entry["id"])
        return text, renderer

    def splits(self, file_id: str) -> List[Dict[str, str]]:
        """The works that data/corrections.json says one source file holds, each to be a file of its own."""
        return self.corrections.get(file_id, {}).get("split", [])

    def omitted(self, file_id: str) -> str:
        """Why data/corrections.json says that a file of the manifest is no text, if it does."""
        return self.corrections.get(file_id, {}).get("omit", "")

    def part_of(self, entry: Dict[str, Any], blocks: List[str]) -> List[str]:
        """The blocks of one of those works: what follows its heading line, up to the next work's."""
        headings = [p["heading"] for p in self.splits(entry["id"])]
        at = [blocks.index(h) for h in headings]
        if at[0] != 0 or at != sorted(at) or any(b.startswith("[^") for b in blocks):
            raise ValueError(f"{entry['id']}: the file cannot be split at {headings}")
        for heading in headings:
            ledger.remove("split-heading", heading)
        i = headings.index(entry["part"]["heading"])
        return blocks[at[i] + 1 : (at + [len(blocks)])[i + 1]]

    def front_matter(self, entry: Dict[str, Any], parsed: Dict[str, Any], script: str) -> Dict[str, Any]:
        frontmatter: Dict[str, Any] = {
            "title": parsed["title"],
            "category": entry.get("category", ""),
            "section": entry.get("section", ""),
            "buddhist": bool(entry.get("buddhist")),
            "script": script,
            "language": entry.get("language", "sa"),
            "gretil_id": output_id(entry),
            "source_url": entry["source_url"],
        }
        if parsed.get("author"):
            frontmatter["author"] = parsed["author"]
        if parsed.get("source_bibl"):
            frontmatter["source_edition"] = parsed["source_bibl"]
        if parsed.get("contributors"):
            frontmatter["contributors"] = parsed["contributors"]
        if parsed.get("licence"):
            frontmatter["licence"] = parsed["licence"]
        if parsed.get("keywords"):
            frontmatter["keywords"] = parsed["keywords"]
        if entry.get("also_in"):
            frontmatter["also_in"] = entry["also_in"]
        return corrected(frontmatter, self.corrections.get(entry["id"], {}))

    def placements(self) -> List[Tuple[Dict[str, Any], Path, str]]:
        """Folder and file name of every cached text of the manifest.

        They are always worked out over the whole manifest, so that a partial run writes each text where a full one
        would.
        """
        parsed: List[Tuple[Dict[str, Any], str]] = []  # with the title that names the file
        for e in self.load_manifest():
            if self.omitted(e["id"]):
                continue
            p = self.parse_entry(e, text=False)  # the text is read when it is written, one at a time
            if p is None:
                continue
            if self.splits(e["id"]):
                parsed.extend((dict(e, part=part), part["title"]) for part in self.splits(e["id"]))
            else:
                parsed.append((e, p["file_title"]))

        # Folder of each text: the manifest's section folder, split by first letter if it is large.
        per_folder = Counter(e["folder"] for e, _ in parsed)
        placed: List[Tuple[Dict[str, Any], str, Path, str]] = []
        for e, title in parsed:
            folder = Path(e["folder"])
            if per_folder[e["folder"]] > BUCKET_LIMIT:
                folder = folder / bucket_of(title)
            placed.append((e, title, folder, sanitize_filename(title)))

        # Two texts with one title in one folder (e.g. several recensions): add the GRETIL id to each. A further
        # file of an index entry ("further_file") never renames the entry's first file.
        clashes: Dict[Tuple[Path, str], List[Dict[str, Any]]] = defaultdict(list)
        for e, _, folder, name in placed:
            clashes[(folder, name)].append(e)
        result = []
        for e, title, folder, name in placed:
            group = clashes[(folder, name)]
            first = [x for x in group if not x.get("further_file")]
            if len(group) > 1 and not (len(first) == 1 and first[0] is e):
                name = sanitize_filename(f"{title}_{e['id']}")
            result.append((e, folder, name))
        return result

    def write_text(self, job: Tuple[Dict[str, Any], str]) -> str:
        """Convert one text and write it to the path given."""
        entry, path = job
        ledger.clear()
        text, _ = self.render(entry, self.parse_entry(entry))
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return entry["id"]

    def existing_ids(self) -> Dict[str, Path]:
        """The texts that the output folder already holds, by GRETIL id."""
        found: Dict[str, Path] = {}
        for md_file in self.output_dir.glob("**/*.md"):
            if md_file.name == "CATALOG.md":
                continue
            fm = read_front_matter(md_file)
            found[fm.get("gretil_id") or md_file.relative_to(self.output_dir).as_posix()] = md_file
        return found

    def convert_all(
        self,
        category: str = "sanskrit",
        limit: Optional[int] = None,
        progress: Optional[Progress] = None,
        prune: bool = False,
        jobs: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Convert the cached texts.

        A full run replaces the output folder, but only once every text has been written to a new folder beside it. It
        refuses to start if the cache lacks a file of the manifest (other than those GRETIL does not serve), or if a
        text that is there now would be gone afterwards (unless `prune` is set).
        """
        manifest = self.load_manifest()
        entries = select(manifest, category)
        if limit:
            entries = entries[:limit]
        full = category == "sanskrit" and not limit
        if full:
            self.remove_stale_folders()

        placed = self.placements()
        cached = {e["id"] for e, _, _ in placed}
        entries = [e for e in entries if not self.omitted(e["id"])]
        missing = [e["id"] for e in entries if e["id"] not in cached]
        if full:
            unavailable = set()
            if UNAVAILABLE_PATH.exists():
                unavailable = {e["id"] for e in json.loads(UNAVAILABLE_PATH.read_text(encoding="utf-8"))}
            absent = [i for i in missing if i not in unavailable]
            if not placed or absent:
                raise IncompleteCacheError(
                    f"{len(absent)} of the manifest's files are not in the cache (data/raw), for example "
                    f"{', '.join(absent[:5]) or 'all of them'}. Nothing was changed; run 'gretil scrape' first."
                )
            lost = sorted(set(self.existing_ids()) - {output_id(e) for e, _, _ in placed}) if self.output_dir.exists() else []
            if lost and not prune:
                raise IncompleteCacheError(
                    f"{len(lost)} texts now in {self.output_dir} would be removed, for example {', '.join(lost[:5])}. "
                    "Nothing was changed; use --prune if they are meant to go."
                )
        else:
            for i in missing:
                logger.warning(f"Raw file missing for {i}")

        wanted = {e["id"] for e in entries}
        todo = [(e, folder, name) for e, folder, name in placed if e["id"] in wanted]

        task_id = None
        if progress:
            task_id = progress.add_task(f"[yellow]Converting {len(todo)} texts to Markdown...", total=len(todo))

        target = self.output_dir
        if full:
            self.output_dir.parent.mkdir(parents=True, exist_ok=True)
            target = Path(tempfile.mkdtemp(prefix=self.staging_prefix("new"), dir=self.output_dir.parent))
            target.chmod(0o755)
        try:
            work = [(e, str(target / folder / f"{name}.md")) for e, folder, name in todo]
            jobs = jobs or min(len(work), os.cpu_count() or 1) or 1
            if jobs > 1:
                with multiprocessing.Pool(jobs) as pool:
                    for _ in pool.imap_unordered(self.write_text, work):
                        if progress and task_id is not None:
                            progress.advance(task_id)
            else:
                for job in work:
                    self.write_text(job)
                    if progress and task_id is not None:
                        progress.advance(task_id)
            self.generate_catalog(target)
        except BaseException:
            if full:
                shutil.rmtree(target, ignore_errors=True)
            raise

        if full:  # swap the folders: files move when GRETIL's sections or titles change
            old = None
            if self.output_dir.exists():
                old = Path(tempfile.mkdtemp(prefix=self.staging_prefix("old"), dir=self.output_dir.parent))
                self.output_dir.rename(old / self.output_dir.name)
            target.rename(self.output_dir)
            if old:
                shutil.rmtree(old)
        return {"total_entries": len(entries), "converted_entries": len({e["id"] for e, _, _ in todo})}

    def staging_prefix(self, kind: str) -> str:
        """The start of the name of a folder that a full run works in; it says which process made it."""
        return f".{self.output_dir.name}-{kind}-{os.getpid()}-"

    def remove_stale_folders(self) -> None:
        """Remove the folders that an interrupted run left beside the output folder.

        Only folders with the names this converter gives are touched, and only those whose process has ended. While
        the output folder itself is missing, a folder of the old texts is the only copy of them and is put back.
        """
        name = re.compile(rf"\.{re.escape(self.output_dir.name)}-(new|old)-(\d+)-\w+")
        if not self.output_dir.parent.is_dir():
            return
        for folder in sorted(self.output_dir.parent.iterdir()):
            match = name.fullmatch(folder.name)
            if not match or folder.is_symlink() or not folder.is_dir() or running(int(match.group(2))):
                continue
            kept = folder / self.output_dir.name
            if match.group(1) == "old" and kept.is_dir() and not self.output_dir.exists():
                logger.warning(f"Putting back {self.output_dir} from {folder}, left by an interrupted run")
                kept.rename(self.output_dir)
            logger.info(f"Removing {folder}, left by an interrupted run")
            shutil.rmtree(folder)

    def generate_catalog(self, output_dir: Optional[Path] = None):
        """Generate texts/CATALOG.md: all texts by GRETIL section, with links to the Markdown and to GRETIL."""
        output_dir = output_dir or self.output_dir
        if not MANIFEST_PATH.exists():
            return
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

        id_to_file: Dict[str, str] = {}
        for md_file in output_dir.glob("**/*.md"):
            if md_file.name == "CATALOG.md":
                continue
            fm = read_front_matter(md_file)
            if fm.get("gretil_id"):
                id_to_file[fm["gretil_id"]] = md_file.relative_to(output_dir).as_posix()

        by_section: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for e in manifest:
            by_section[e["section"]].append(e)
        def files(e: Dict[str, Any]) -> List[str]:
            ids = [p["id"] for p in self.splits(e["id"])] or [e["id"]]
            return [id_to_file[i] for i in ids if i in id_to_file]

        converted = sum(1 for e in manifest if files(e))
        buddhist = sum(1 for e in manifest if e.get("buddhist"))

        lines = [
            "# GRETIL Sanskrit texts: catalog\n",
            "The Sanskrit texts of [GRETIL (Göttingen Register of Electronic Texts in Indian Languages)]"
            "(https://gretil.sub.uni-goettingen.de/gretil.html) that [the manifest](../data/manifest.json) lists, "
            "by GRETIL's own sections.\n",
            f"**Texts listed:** {len(manifest)} ({buddhist} Buddhist: the sections *Religious Literature / Buddhist* and "
            f"*Philosophy / Buddhist*). **Converted:** {converted}.\n\n"
            "The others are linked on GRETIL's index page but not served by it, or hold no text.\n",
            "## Sections\n",
        ]
        for section, items in by_section.items():
            lines.append(f"- {section} ({len(items)})")
        lines.append("\n---\n")

        for section, items in by_section.items():
            lines.append(f"## {section}\n")
            lines.append(f"Total: {len(items)} texts. Folder: `{items[0]['folder']}/`\n")
            lines.append("| # | Title | GRETIL ID | Type | Markdown Link | Source |")
            lines.append("|---|---|---|---|---|---|")
            for e in items:
                link = ", ".join(f"[{Path(rel).stem}]({rel.replace(' ', '%20')})" for rel in files(e)) or (
                    "*(not a text)*" if self.omitted(e["id"]) else "*(not available)*")
                lines.append(
                    f"| {e['index']} | {readable.escape(e['catalog_title']).replace('|', chr(92) + '|')} | `{e['id']}` | `{e['file_type']}` | {link} | "
                    f"[Source]({e['source_url']}) |"
                )
            lines.append("\n---\n")

        catalog_path = output_dir / "CATALOG.md"
        catalog_path.parent.mkdir(parents=True, exist_ok=True)
        catalog_path.write_text("\n".join(lines), encoding="utf-8")
