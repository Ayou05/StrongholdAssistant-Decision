#!/usr/bin/env python3
"""Leave-one-match-out badge baseline; a diagnostic, not a deployable model.

Run: uv run --with scikit-learn --with scikit-image python tools/evaluate_tier_baseline.py
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


def evaluate(index: Path) -> int:
    try:
        import numpy as np
        from PIL import Image, ImageOps
        from scipy.ndimage import gaussian_filter
        from skimage.feature import hog
        from sklearn.svm import SVC
    except ImportError as exc:
        raise SystemExit("需要 scikit-learn 与 scikit-image；按文件顶部命令运行") from exc

    samples = json.loads(index.read_text(encoding="utf-8"))["samples"]
    root = index.parent

    def feature(sample: dict) -> np.ndarray:
        with Image.open(root / sample["file"]) as image:
            gray = ImageOps.autocontrast(image.convert("L")).resize((64, 64))
            pixels = np.asarray(gray, dtype=np.float32) / 255.0
        pixels = gaussian_filter(pixels, sigma=0.3)
        return hog(pixels, orientations=9, pixels_per_cell=(8, 8), cells_per_block=(2, 2))

    features = [feature(sample) for sample in samples]
    matches = sorted({sample["match"] for sample in samples if sample["source_kind"] == "gameplay"})
    total = correct = 0
    print("留出整局｜预览图仅参与训练，不计入成绩")
    for match in matches:
        train = [i for i, sample in enumerate(samples) if sample["match"] != match]
        test = [i for i, sample in enumerate(samples) if sample["match"] == match]
        x = np.stack([features[i] for i in train])
        y = np.array([samples[i]["tier"] for i in train])
        model = SVC(kernel="rbf", C=10, gamma="scale").fit(x, y)
        actual = np.array([samples[i]["tier"] for i in test])
        predicted = model.predict(np.stack([features[i] for i in test]))
        hits = int(np.count_nonzero(actual == predicted))
        correct += hits
        total += len(test)
        theme = samples[test[0]]["theme"]
        missing = sorted(set(actual) - set(y))
        print(f"{match} ({theme})：{hits}/{len(test)}；训练集缺少等阶 {missing or '无'}")
    print(f"合计：{correct}/{total}；训练样本等阶分布 {dict(sorted(Counter(sample['tier'] for sample in samples).items()))}")
    print("这只比较简单基线；不能把训练集分数或主题预览当作实战准确率。")
    return 0


if __name__ == "__main__":
    evaluate(Path(__file__).resolve().parents[1] / "out/tier-dataset/index.json")
