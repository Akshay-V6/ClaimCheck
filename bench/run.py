"""Train the scorer on RAGTruth's training split and measure it on the test split.

    python bench/run.py            train, evaluate, write model.json and results.json
    python bench/run.py --check    evaluate the committed model only

Thresholds are chosen by cross-validation inside the training split. The test split is used
once, for the numbers in results.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from dataset import ROOT, features
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, confusion_matrix, f1_score, roc_auc_score
from sklearn.model_selection import GroupKFold

from claimcheck.scorer import MODEL_PATH, load_model

FLAG_FEATURES = ("num_unmatched", "reversed")


def new_model() -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        learning_rate=0.06, max_iter=300, max_leaf_nodes=15, min_samples_leaf=60, l2_regularization=5, random_state=0
    )


def export(model: HistGradientBoostingClassifier) -> dict:
    trees = []
    for (predictor,) in model._predictors:
        nodes = [
            [round(float(n["value"]), 5)]
            if n["is_leaf"]
            else [int(n["feature_idx"]), float(f"{n['num_threshold']:.9g}"), int(n["left"]), int(n["right"])]
            for n in predictor.nodes
        ]
        trees.append(nodes)
    return {"base": float(model._baseline_prediction.ravel()[0]), "trees": trees}


def out_of_fold(x: np.ndarray, y: np.ndarray, groups: np.ndarray) -> np.ndarray:
    scores = np.zeros(len(y))
    for fit, held in GroupKFold(5).split(x, y, groups):
        scores[held] = new_model().fit(x[fit], y[fit]).predict_proba(x[held])[:, 1]
    return scores


def curve(y: np.ndarray, scores: np.ndarray) -> tuple[np.ndarray, ...]:
    order = np.argsort(-scores)
    hits = np.cumsum(y[order])
    precision, recall = hits / np.arange(1, len(y) + 1), hits / y.sum()
    return scores[order], precision, recall, 2 * precision * recall / np.maximum(precision + recall, 1e-9)


def by_response(ids: np.ndarray, values: np.ndarray) -> np.ndarray:
    unique, position = np.unique(ids, return_inverse=True)
    out = np.zeros(len(unique))
    np.maximum.at(out, position, values)
    return out


def measure(y: np.ndarray, flagged: np.ndarray) -> dict[str, float]:
    hit = float((y & flagged).sum())
    precision, recall = hit / max(1, flagged.sum()), hit / max(1, y.sum())
    f1 = 2 * precision * recall / max(1e-9, precision + recall)
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def train(data: dict[str, np.ndarray]) -> None:
    fit = data["split"] == "train"
    x, y, groups = data["x"][fit], data["y"][fit], data["source"][fit]
    problem = (y > 0).astype(int)
    scores, precision, recall, f1 = curve(problem, held := out_of_fold(x, problem, groups))
    reliable = np.arange(len(scores)) > 500  # ignore the noisy start of the curve
    ids = data["response"][fit]
    report_scores, _, _, report_f1 = curve(by_response(ids, problem), by_response(ids, held))
    thresholds = {
        "thorough": scores[np.argmax(recall >= 0.75)],
        "balanced": scores[np.argmax(f1)],
        "strict": scores[np.where(reliable & (precision >= 0.65))[0].max()],
        "report": report_scores[np.argmax(report_f1)],
    }
    bad = y > 0
    payload = {
        "features": data["names"].tolist(),
        "thresholds": {k: round(float(v), 4) for k, v in thresholds.items()},
        "risk": export(new_model().fit(x, problem)),
        "conflict": export(new_model().fit(x[bad], (y[bad] == 1).astype(int))),
    }
    MODEL_PATH.write_text(json.dumps(payload, separators=(",", ":")))
    load_model.cache_clear()
    print("Thresholds:", payload["thresholds"])
    print("Cross-validated AUC:", round(float(roc_auc_score(problem, held)), 4), "F1:", round(float(f1.max()), 4))
    names = data["names"].tolist()
    for name in FLAG_FEATURES:
        fired = x[:, names.index(name)] > 0
        print(f"  {name}: fires on {fired.sum()} training sentences, precision {problem[fired].mean():.3f}")


def unseen_domain(data: dict[str, np.ndarray]) -> dict[str, float]:
    """Test AUC on each kind of source after training only on the other two."""
    fit, y = data["split"] == "train", (data["y"] > 0).astype(int)
    result = {}
    for task in np.unique(data["task"]):
        here = data["task"] == task
        model = new_model().fit(data["x"][fit & ~here], y[fit & ~here])
        test = ~fit & here
        result[str(task)] = round(float(roc_auc_score(y[test], model.predict_proba(data["x"][test])[:, 1])), 4)
    return result


def evaluate(data: dict[str, np.ndarray]) -> dict:
    model = load_model()
    test = data["split"] == "test"
    x, y, ids, task = data["x"][test], data["y"][test], data["response"][test], data["task"][test]
    names = data["names"].tolist()
    problem = y > 0
    risk = np.array([model.risk.probability(row) for row in x.tolist()])
    conflict = np.array([model.conflict.probability(row) for row in x.tolist()])
    forced = (x[:, [names.index(n) for n in FLAG_FEATURES]] > 0).any(axis=1)
    overlap = 1 - x[:, names.index("cover_best")]
    train_mask = data["split"] == "train"
    train_overlap = 1 - data["x"][train_mask][:, names.index("cover_best")]
    cut, _, _, f1 = curve((data["y"][train_mask] > 0).astype(int), train_overlap)

    def flags(level: str) -> np.ndarray:
        return (risk >= model.thresholds[level]) | forced

    flagged = flags("balanced")
    verdict = np.where(~flagged, 0, np.where(data["conflict"][test] | (conflict >= 0.5), 1, 2))
    report_truth = by_response(ids, problem) > 0
    report_flag = by_response(ids, risk) >= model.thresholds["report"]
    return {
        "dataset": "RAGTruth test split",
        "sentences": int(test.sum()),
        "responses": len(np.unique(ids)),
        "problem_rate_sentences": round(float(problem.mean()), 4),
        "problem_rate_responses": round(float(report_truth.mean()), 4),
        "sentence": {
            "auc": round(float(roc_auc_score(problem, risk)), 4),
            "average_precision": round(float(average_precision_score(problem, risk)), 4),
            **{level: measure(problem, flags(level)) for level in ("thorough", "balanced", "strict")},
            "model_without_rules": measure(problem, risk >= model.thresholds["balanced"]),
            "auc_by_source": {
                str(t): round(float(roc_auc_score(problem[task == t], risk[task == t])), 4) for t in np.unique(task)
            },
        },
        "three_way": {
            "macro_f1": round(float(f1_score(y, verdict, average="macro")), 4),
            "type_accuracy_when_flagged": round(float((verdict == y)[flagged & problem].mean()), 4),
            "confusion_rows_truth": confusion_matrix(y, verdict).tolist(),
        },
        "response": measure(report_truth, report_flag),
        "baselines": {
            "word_overlap_auc": round(float(roc_auc_score(problem, overlap)), 4),
            "word_overlap_sentence": measure(problem, overlap >= cut[np.argmax(f1)]),
            "flag_everything_sentence": measure(problem, np.ones(len(y), bool)),
            "flag_everything_response": measure(report_truth, np.ones(len(report_truth), bool)),
        },
        "unseen_domain_auc": unseen_domain(data),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="evaluate the committed model without training")
    args = parser.parse_args()
    data = features()
    if not args.check:
        train(data)
    results = evaluate(data)
    print(json.dumps(results, indent=2))
    Path(ROOT / "results.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
