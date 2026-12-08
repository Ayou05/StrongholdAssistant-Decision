from __future__ import annotations

import unittest

from data_etl.prts import _strategy_identity


class StrategyHeadingTests(unittest.TestCase):
    def test_previous_prts_heading(self) -> None:
        self.assertEqual(
            _strategy_identity("阿米娅 发起【众志合一】 初始生命值 25 被动效果"),
            ("阿米娅", "众志合一"),
        )

    def test_december_prts_heading(self) -> None:
        self.assertEqual(
            _strategy_identity("阿米娅 初始生命值 25 【众志合一】 被动效果"),
            ("阿米娅", "众志合一"),
        )

    def test_missing_strategy_title(self) -> None:
        self.assertIsNone(_strategy_identity("阿米娅 初始生命值 25 被动效果"))


if __name__ == "__main__":
    unittest.main()
