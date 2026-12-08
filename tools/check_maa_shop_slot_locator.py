#!/usr/bin/env python3
"""Check the MAA cost-diamond slot fallback on reviewed 1280x720 shop frames.

Run: uv run --with opencv-python-headless python tools/check_maa_shop_slot_locator.py
"""

from pathlib import Path


def main() -> int:
    try:
        import cv2
    except ImportError as exc:
        raise SystemExit("需要 OpenCV；按文件顶部命令运行") from exc

    root = Path(__file__).resolve().parents[1]
    cases = {
        "docs/testing/evidence/maa-terminal-tier-round-02.png": [225, 365, 527, 689, 851, 1013],
        "docs/testing/evidence/maa-terminal-tier-round-04.png": [225, 365, 527, 689, 851, 1013],
        "docs/testing/evidence/maa-terminal-tier-round-06.png": [203, 365, 527, 689, 851, 1013],
        "docs/testing/evidence/maa-terminal-tier-round-07.png": [203, 365, 527, 689, 851, 1013],
        "docs/testing/evidence/maa-ursus-shop-no-buy.png": [225, 401, 563, 725, 887, 1049],
        "docs/testing/evidence/maa-closure-shop-no-buy.png": [389, 565, 727, 889, 1051],
        "docs/testing/evidence/maa-closure-level12-20261203-first-shop.png": [565, 727, 889, 1051],
        "docs/testing/evidence/maa-closure-speedy-20261203-first-shop.png": [389, 565, 727, 889, 1051],
        "docs/testing/evidence/maa-speedy-after-first-buy-20261203.png": [389, 565, 889, 1051],
        "src/StrongholdAssistant.Tests/TestData/board-map_intro.bmp": [],
        "src/StrongholdAssistant.Tests/TestData/info-ingame-1920x1080.png": [],
    }
    for relative, expected in cases.items():
        image = cv2.imread(str(root / relative))
        if image is None:
            raise FileNotFoundError(relative)
        image = cv2.resize(image, (1280, 720))
        gray = cv2.cvtColor(image[510:545, 120:1133], cv2.COLOR_BGR2GRAY)
        _, dark = cv2.threshold(gray, 60, 255, cv2.THRESH_BINARY_INV)
        contours, _ = cv2.findContours(dark, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        found = sorted({120 + x + width // 2 for contour in contours
                        for x, y, width, height in [cv2.boundingRect(contour)]
                        if 25 <= width <= 29 and 19 <= height <= 22
                        and cv2.contourArea(contour) >= width * height * .65})
        if found != expected:
            raise AssertionError(f"{relative}: expected {expected}, got {found}")
        print(f"{Path(relative).name}: {len(found)} 个费用徽章中心")
    print(f"{len(cases)} 张画面通过；包含三套主题的商店与两张非商店画面。仅验证离线定位，尚未验证 MAA 自动购买。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
