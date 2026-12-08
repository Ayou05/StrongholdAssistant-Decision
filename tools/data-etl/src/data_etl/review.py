from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .client import SourceError


PARSER_VERSION = "0.2.3"


@dataclass(frozen=True)
class ReviewBundle:
    root: Path
    manifest: dict[str, Any]
    extracts: dict[str, Any]
    comparison: dict[str, Any]

    @property
    def generated_at(self) -> str:
        return str(self.manifest["generatedAt"])

    def page(self, page_id: str) -> dict[str, Any]:
        for page in self.manifest["pages"]:
            if page["id"] == page_id:
                return page
        raise SourceError(f"review bundle is missing page {page_id}")

    def page_path(self, page_id: str, kind: str) -> Path:
        page = self.page(page_id)
        return self.root / page["files"][kind]

    def page_text(self, page_id: str) -> str:
        return self.page_path(page_id, "text").read_text(encoding="utf-8")

    def source_ref(self, page_id: str) -> dict[str, Any]:
        page = self.page(page_id)
        return {
            "url": page["finalUrl"],
            "title": page["title"],
            "revid": page.get("revisionId"),
            "sha256": page["htmlSha256"],
            "fetchedAt": page["fetchedAt"],
            "parserVersion": PARSER_VERSION,
            "excerpt": None,
            "confidence": "high",
        }


def load_review(path: Path) -> ReviewBundle:
    root = path.resolve()
    required = ("manifest.json", "extracts.json", "comparison.json")
    missing = [name for name in required if not (root / name).is_file()]
    if missing:
        raise SourceError(f"review bundle is missing: {', '.join(missing)}")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    extracts = json.loads((root / "extracts.json").read_text(encoding="utf-8"))
    comparison = json.loads((root / "comparison.json").read_text(encoding="utf-8"))
    return ReviewBundle(root=root, manifest=manifest, extracts=extracts, comparison=comparison)
