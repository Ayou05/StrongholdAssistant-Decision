from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from data_etl.client import SourceError
from data_etl.prts import parse_maps
from data_etl.review import ReviewBundle


class PrtsMapTests(unittest.TestCase):
    def test_battlefield_page_keeps_mode_ranges_as_source_text(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "maps.html").write_text('''
                <meta charset="utf-8"><div class="mw-parser-output">
                  <div class="mw-heading mw-heading2"><h2 id="#01">#01</h2></div>
                  <ul><li>该地图是【极速模拟】、【标准模拟】及【规程等级1】~【规程等级4】的固定地图。</li></ul>
                  <div class="mw-heading mw-heading2"><h2 id="#02">#02</h2></div>
                  <ul><li>该地图可出现于【规程等级5】~【规程等级20】中。</li></ul>
                </div>''', encoding="utf-8")
            bundle = ReviewBundle(root, {"pages": [{
                "id": "battlefield-index", "title": "卫戍协议·规程/战场一览",
                "finalUrl": "https://prts.wiki/w/卫戍协议·规程/战场一览",
                "revisionId": 451034, "htmlSha256": "0" * 64,
                "fetchedAt": "2026-12-05T00:00:00Z", "files": {"html": "maps.html"},
            }]}, {}, {})
            maps = parse_maps(bundle)
            self.assertEqual([row["id"] for row in maps], ["prts-map-01", "prts-map-02"])
            self.assertIn("极速模拟", maps[0]["availability"][0])
            self.assertIn("规程等级20", maps[1]["availability"][0])
            self.assertEqual(maps[0]["provenance"]["availability"]["source"]["revid"], 451034)

    def test_changed_page_without_map_stops_new_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "maps.html").write_text("<html><h2>战场一览</h2></html>", encoding="utf-8")
            bundle = ReviewBundle(root, {"pages": [{
                "id": "battlefield-index", "title": "卫戍协议·规程/战场一览",
                "finalUrl": "https://prts.wiki/w/卫戍协议·规程/战场一览",
                "revisionId": 451034, "htmlSha256": "0" * 64,
                "fetchedAt": "2026-12-05T00:00:00Z", "files": {"html": "maps.html"},
            }]}, {}, {})
            with self.assertRaisesRegex(SourceError, "没有读出地图"):
                parse_maps(bundle)


if __name__ == "__main__":
    unittest.main()
