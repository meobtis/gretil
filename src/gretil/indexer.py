import json
import logging
import re
import unicodedata
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from bs4 import BeautifulSoup, Tag

from .client import GRETILClient
from .config import BASE_URL, INDEX_URL, MANIFEST_PATH, RAW_DIR
from .selection import select

logger = logging.getLogger("gretil.indexer")

# The two sections GRETIL itself files under Buddhism: "Religious Literature / Buddhist" and "Philosophy / Buddhist".
BUDDHIST_SECTIONS = {"RLBuddh": "Buddhist Religious Literature", "Bauddha": "Buddhist Philosophy"}

# Parts of GRETIL's Sanskrit section that are not Sanskrit texts: excerpts from the Old Javanese section.
SKIPPED_SECTIONS = {"SktIndon_excerpts"}

TEI_RE = re.compile(r"corpustei/(?!transformations).*\.xml$")
OUTLINE_RE = re.compile(r"^outline-(\d+)$")


def clean_heading(text: str) -> str:
    """Section name without the parenthetical notes, e.g. 'Saiva (see also Philosophy / Saiva)' -> 'Saiva'."""
    return re.sub(r"\s*\([^)]*\)", "", text).strip()


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


class GRETILIndexer:
    """Indexes the Sanskrit texts of GRETIL (https://gretil.sub.uni-goettingen.de/gretil.html).

    The index page is an outline: language > section > subsection, each with a list of texts. The manifest records,
    for every TEI XML and legacy .htm file that an entry links to, its section path and where it lives in the
    repository, so that texts/ follows the same structure. An entry's first TEI file (or, without one, its first .htm
    file) stands for the entry; each of its other files is an entry of its own, marked "further_file": further parts,
    recensions and versions.
    """

    def __init__(self, client: GRETILClient):
        self.client = client

    async def fetch_index_page(self, force: bool = False) -> str:
        cache_path = RAW_DIR / "gretil_index.html"
        return await self.client.fetch(INDEX_URL, cache_path=cache_path, force=force)

    @staticmethod
    def section_chain(text_div: Tag) -> List[Tuple[str, str]]:
        """[(heading id, heading text), …] from the top level down to the section a list of texts belongs to."""
        chain: List[Tuple[str, str]] = []
        node = text_div.parent
        while node is not None:
            classes = node.get("class") or [] if hasattr(node, "get") else []
            if node.name == "div" and any(OUTLINE_RE.match(c) for c in classes):
                heading = node.find(re.compile(r"^h[1-6]$"), recursive=False)
                if heading is not None:
                    chain.append((heading.get("id") or "", heading.get_text(" ", strip=True)))
            node = node.parent
        return list(reversed(chain))

    @staticmethod
    def link_label(link: Tag) -> str:
        """What the index page says about one link of an entry: the link's own words, or the words before it."""

        def words(node) -> str:
            text = node.get_text(" ", strip=True) if isinstance(node, Tag) else str(node).strip()
            return " ".join(text.split()).strip(" :,()")

        generic = re.compile(r"(?i)^(TEI-conformant XML|(Analytic|Plain) Transformation.*|Download from|)$")
        if not generic.match(words(link)):
            return words(link)
        node = link
        while node is not None and node.name != "li":
            for sibling in node.previous_siblings:
                if isinstance(sibling, Tag) and sibling.name in ("a", "br", "img"):
                    continue
                if not generic.match(words(sibling)):
                    return words(sibling)
            node = node.parent
        return ""

    def extract_entries(self, soup: BeautifulSoup) -> List[Dict[str, Any]]:
        entries: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        positions: Dict[str, int] = {}
        further: List[Tuple[str, str, Tag, Dict[str, Any]]] = []  # first file's id, url, link, shared fields

        for text_div in soup.find_all("div", class_=re.compile(r"outline-text-\d")):
            chain = self.section_chain(text_div)
            if not chain or chain[0][0] != "Sanskrit" or len(chain) < 2:
                continue  # other languages, introduction, secondary resources
            if any(sid in SKIPPED_SECTIONS for sid, _ in chain):
                continue
            section_id = chain[-1][0]
            names = [clean_heading(t) for _, t in chain[1:]]
            category = BUDDHIST_SECTIONS.get(section_id) or " / ".join(names)

            for lst in text_div.find_all(["ol", "ul"], recursive=False):
                for li in lst.find_all("li", recursive=False):
                    anchors: "OrderedDict[str, Tag]" = OrderedDict()
                    for a in li.find_all("a"):
                        href = a.get("href")
                        # an icon and a text often link to the same file: keep the one with words
                        if href and (href not in anchors or not anchors[href].get_text(strip=True)):
                            anchors[href] = a
                    xml_links = [l for l in anchors if TEI_RE.search(l)]
                    htm_links = [l for l in anchors
                                 if l.endswith(".htm") and "1_sanskr" in l and "transformations" not in l]
                    if xml_links:
                        url = xml_links[0]
                    elif htm_links:
                        url = htm_links[0]
                    else:
                        continue  # a cross-reference, or a text that lives elsewhere (e.g. TITUS)

                    positions[section_id] = positions.get(section_id, 0) + 1
                    file_id = Path(url).stem
                    section_name = " / ".join(names)
                    if file_id in entries:  # listed in several sections: keep the first, note the others
                        entries[file_id].setdefault("also_in", []).append(section_name)
                        continue
                    shared = {
                        "index": positions[section_id],
                        "catalog_title": li.get_text().splitlines()[0].strip(),
                        "section_id": section_id,
                        "category": category,
                        "section": section_name,
                        "folder": "/".join(slug(n) for n in names),
                        "buddhist": section_id in BUDDHIST_SECTIONS,
                    }
                    entries[file_id] = self.entry(url, shared)
                    further.extend((file_id, other, anchors[other], shared)
                                   for other in xml_links + htm_links if other != url)

        extra: Dict[str, List[Dict[str, Any]]] = {}
        seen = set(entries)
        titles = set()
        for first, url, link, shared in further:
            file_id = Path(url).stem
            if file_id in seen:
                continue
            seen.add(file_id)
            label = self.link_label(link) or file_id
            record = self.entry(url, shared)
            title = f"{shared['catalog_title']} [{label}]"
            if title in titles:
                title = f"{shared['catalog_title']} [{label}: {file_id}]"
            titles.add(title)
            record.update(catalog_title=title, further_file=True)
            extra.setdefault(first, []).append(record)
        return [x for file_id, e in entries.items() for x in [e, *extra.get(file_id, [])]]

    @staticmethod
    def entry(url: str, shared: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": Path(url).stem,
            "index": shared["index"],
            "catalog_title": shared["catalog_title"],
            "relative_url": url,
            "source_url": url if url.startswith("http") else f"{BASE_URL}/{url.lstrip('/')}",
            "file_type": "tei_xml" if TEI_RE.search(url) else "legacy_htm",
            **{k: shared[k] for k in ("section_id", "category", "section", "folder", "buddhist")},
            "language": "sa",
        }

    async def build_manifest(
        self,
        category: str = "sanskrit",
        limit: Optional[int] = None,
        force: bool = False,
        progress=None,
    ) -> List[Dict[str, Any]]:
        html = await self.fetch_index_page(force=force)
        soup = BeautifulSoup(html, "html.parser")
        # The manifest always has every Sanskrit text, so that the repository stays complete;
        # `category` only narrows what a run of the tool is reported on.
        all_entries = self.extract_entries(soup)
        if not all_entries:
            raise RuntimeError("GRETIL's index page is empty or unreadable; data/manifest.json is left as it is.")

        MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST_PATH.write_text(json.dumps(all_entries, ensure_ascii=False, indent=2), encoding="utf-8")

        selected = select(all_entries, category)
        return selected[:limit] if limit else selected
