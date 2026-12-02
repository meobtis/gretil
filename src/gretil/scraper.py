import asyncio
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
from rich.progress import Progress

from .client import GRETILClient
from .config import MANIFEST_PATH, RAW_LEGACY_DIR, RAW_XML_DIR, UNAVAILABLE_PATH
from .selection import select

logger = logging.getLogger("gretil.scraper")


class GRETILScraper:
    """Downloads raw TEI XML and legacy files for texts listed in manifest.json."""

    def __init__(self, client: GRETILClient):
        self.client = client

    def load_manifest(self) -> List[Dict[str, Any]]:
        if not MANIFEST_PATH.exists():
            raise FileNotFoundError(
                f"Manifest not found at {MANIFEST_PATH}. Run 'gretil index' first."
            )
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    def get_cache_path(self, entry: Dict[str, Any]) -> Path:
        file_id = entry["id"]
        file_type = entry.get("file_type", "tei_xml")
        if file_type == "tei_xml":
            return RAW_XML_DIR / f"{file_id}.xml"
        else:
            return RAW_LEGACY_DIR / f"{file_id}.htm"

    async def scrape_entry(self, entry: Dict[str, Any], force: bool = False) -> Optional[bool]:
        """True if the file is in the cache, False if GRETIL does not serve it, None if the download failed."""
        url = entry["source_url"]
        cache_path = self.get_cache_path(entry)
        try:
            content = await self.client.fetch(url, cache_path=cache_path, force=force)
            if not content.strip():
                logger.warning(f"{entry['id']}: GRETIL lists it, but the file is not there ({url})")
                return False
            return True
        except Exception as e:
            logger.error(f"Failed to download {entry['id']} from {url}: {e}")
            return None

    async def scrape_all(
        self,
        category: str = "all",
        limit: Optional[int] = None,
        force: bool = False,
        progress: Optional[Progress] = None,
    ) -> Dict[str, int]:
        entries = select(self.load_manifest(), category)

        if limit:
            entries = entries[:limit]

        task_id = None
        if progress:
            task_id = progress.add_task(
                f"[green]Scraping {len(entries)} GRETIL texts...",
                total=len(entries),
            )

        success = 0
        unavailable: List[Dict[str, Any]] = []
        errors: List[str] = []

        async def worker(item):
            nonlocal success
            ok = await self.scrape_entry(item, force=force)
            if ok:
                success += 1
            elif ok is None:
                errors.append(item["id"])
            else:
                unavailable.append({k: item[k] for k in ("id", "catalog_title", "source_url", "section")})
            if progress and task_id is not None:
                progress.advance(task_id)

        await asyncio.gather(*(worker(e) for e in entries))

        # Texts that GRETIL's index lists but that it does not serve (404 or empty); a complete run records them. A
        # download that failed for another reason says nothing about that, so it leaves the record as it was.
        if category == "sanskrit" and not limit:
            if errors and UNAVAILABLE_PATH.exists():
                before = json.loads(UNAVAILABLE_PATH.read_text(encoding="utf-8"))
                unavailable += [e for e in before if e["id"] in errors]
            unavailable.sort(key=lambda e: e["id"])
            UNAVAILABLE_PATH.write_text(json.dumps(unavailable, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        return {
            "total": len(entries),
            "success": success,
            "unavailable": len(entries) - success - len(errors),
            "failed": len(errors),
        }
