"""Turn a comparison into a verdict with two small gradient-boosted tree models.

The trees are trained by bench/train.py and stored as JSON, so checking a report needs
neither scikit-learn nor a GPU.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from .checks import Comparison

Verdict = Literal["supported", "contradicted", "unverifiable"]
Sensitivity = Literal["thorough", "balanced", "strict"]
MODEL_PATH = Path(__file__).with_name("model.json")
CONFLICTS = {"number_conflict", "opposite", "negation", "direction"}
# These facts are worth a reader's attention whatever the model thinks.
ALWAYS_FLAG = {"number_conflict", "number_missing", "negation", "direction"}


@dataclass
class Trees:
    base: float
    trees: list[list[list[float]]]  # node: [feature, threshold, left, right] or [value]

    def probability(self, row: list[float]) -> float:
        total = self.base
        for nodes in self.trees:
            node = nodes[0]
            while len(node) == 4:
                node = nodes[int(node[2] if row[int(node[0])] <= node[1] else node[3])]
            total += node[0]
        return 1 / (1 + math.exp(-total))


@dataclass
class Model:
    features: list[str]
    risk: Trees
    conflict: Trees
    thresholds: dict[str, float]

    def score(self, comparison: Comparison) -> tuple[float, float]:
        """Chance the sentence has a problem, and chance that the problem is a contradiction."""
        row = [float(comparison.features[name]) for name in self.features]
        return self.risk.probability(row), self.conflict.probability(row)

    def verdict(self, comparison: Comparison, sensitivity: Sensitivity = "balanced") -> tuple[Verdict, float]:
        risk, conflict = self.score(comparison)
        kinds = {f.kind for f in comparison.findings}
        if risk < self.thresholds[sensitivity] and not kinds & ALWAYS_FLAG:
            return "supported", risk
        return ("contradicted" if kinds & CONFLICTS or conflict >= 0.5 else "unverifiable"), risk


@lru_cache(maxsize=1)
def load_model(path: Path = MODEL_PATH) -> Model:
    raw = json.loads(path.read_text())
    return Model(raw["features"], Trees(**raw["risk"]), Trees(**raw["conflict"]), raw["thresholds"])
