"""Predictive compliance model.

The authoritative compliance answer is the rule engine. This model adds an
*advisory* probability that a program is fully compliant.

Training data:
1. Real labelled rows supplied by the university (CSV/XLSX or ``TrainingSample``).
2. Otherwise a synthetic set generated from the configured rules (clearly
   marked as synthetic in the metadata). Synthetic data lets the feature
   pipeline work out of the box; replace it with real historical decisions
   for a meaningful model.
"""
from __future__ import annotations

import csv
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import accuracy_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from backend.compliance.metrics import FEATURE_KEYS
from backend.config import Settings, get_settings

logger = logging.getLogger(__name__)

LABEL_KEYS = ("compliant", "label", "target", "is_compliant")


@dataclass
class ModelInfo:
    available: bool
    path: str
    trained_at: str | None = None
    samples: int | None = None
    source: str | None = None
    accuracy: float | None = None
    roc_auc: float | None = None


def model_path(settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    return settings.resolve(settings.compliance_model_path)


def metadata_path(settings: Settings | None = None) -> Path:
    path = model_path(settings)
    return path.with_suffix(path.suffix + ".json")


def load_model(settings: Settings | None = None):
    path = model_path(settings)
    if not path.exists():
        return None
    try:
        payload = joblib.load(path)
    except Exception as exc:  # corrupt/incompatible artifact -> retrain
        logger.warning("could not load compliance model %s: %s", path, exc)
        return None
    if not isinstance(payload, dict) or payload.get("features") != list(FEATURE_KEYS):
        logger.warning("compliance model feature mismatch; retraining")
        return None
    return payload


def model_info(settings: Settings | None = None) -> ModelInfo:
    path = model_path(settings)
    meta_file = metadata_path(settings)
    if not path.exists():
        return ModelInfo(available=False, path=str(path))
    meta: dict = {}
    if meta_file.exists():
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    return ModelInfo(
        available=True,
        path=str(path),
        trained_at=meta.get("trained_at"),
        samples=meta.get("samples"),
        source=meta.get("source"),
        accuracy=meta.get("accuracy"),
        roc_auc=meta.get("roc_auc"),
    )


def ensure_model(
    requirements: Iterable[dict] | None = None,
    *,
    settings: Settings | None = None,
    samples: int = 4000,
    force: bool = False,
) -> dict:
    """Load the saved model, or train a synthetic one on first use."""
    settings = settings or get_settings()
    if not force:
        payload = load_model(settings)
        if payload is not None:
            return payload
    if not settings.compliance_model_auto_train and not force:
        raise RuntimeError("compliance model is missing and auto-training is disabled")
    rows, labels = synthetic_dataset(list(requirements or []), n=samples)
    return train_model(rows, labels, source="synthetic-default-rules", settings=settings)


def predict_probability(features: dict, *, settings: Settings | None = None) -> float | None:
    payload = load_model(settings)
    if payload is None:
        return None
    vector = [[_clean(features.get(k)) for k in FEATURE_KEYS]]
    try:
        return round(float(payload["model"].predict_proba(vector)[0][1]), 4)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("compliance prediction failed: %s", exc)
        return None


def train_model(
    rows: list[dict],
    labels: list[int],
    *,
    source: str,
    settings: Settings | None = None,
    test_size: float = 0.2,
    seed: int = 42,
) -> dict:
    if len(rows) < 20:
        raise ValueError("need at least 20 training rows")
    labels_arr = np.asarray(labels, dtype=int)
    if len(set(labels_arr.tolist())) < 2:
        raise ValueError("training data must contain both compliant and non-compliant rows")

    X = np.asarray([[_clean(r.get(k)) for k in FEATURE_KEYS] for r in rows], dtype=float)
    X_train, X_test, y_train, y_test = train_test_split(
        X, labels_arr, test_size=test_size, random_state=seed, stratify=labels_arr
    )

    model = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            (
                "forest",
                RandomForestClassifier(
                    n_estimators=200,
                    max_depth=10,
                    min_samples_leaf=3,
                    class_weight="balanced",
                    n_jobs=-1,
                    random_state=seed,
                ),
            ),
        ]
    )
    model.fit(X_train, y_train)

    proba = model.predict_proba(X_test)[:, 1]
    pred = (proba >= 0.5).astype(int)
    metrics = {
        "accuracy": round(float(accuracy_score(y_test, pred)), 4),
        "precision": round(float(precision_score(y_test, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, proba)), 4) if len(set(y_test.tolist())) > 1 else None,
    }

    import datetime

    meta = {
        "trained_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "samples": len(rows),
        "source": source,
        "features": list(FEATURE_KEYS),
        **metrics,
    }
    payload = {"model": model, "features": list(FEATURE_KEYS), "metadata": meta}

    path = model_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(payload, path)
    metadata_path(settings).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("trained compliance model on %s rows (%s): %s", len(rows), source, metrics)
    return payload


def train_from_csv(
    csv_path: str | Path,
    *,
    source: str | None = None,
    settings: Settings | None = None,
    seed: int = 42,
) -> dict:
    rows, labels = load_training_csv(csv_path)
    return train_model(rows, labels, source=source or f"csv:{Path(csv_path).name}", settings=settings, seed=seed)


def load_training_csv(csv_path: str | Path) -> tuple[list[dict], list[int]]:
    path = Path(csv_path)
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError("training CSV has no header")
        label_key = next((k for k in LABEL_KEYS if k in reader.fieldnames), None)
        if label_key is None:
            raise ValueError(f"training CSV needs one of these label columns: {', '.join(LABEL_KEYS)}")
        missing = [k for k in FEATURE_KEYS if k not in reader.fieldnames]
        if missing:
            raise ValueError(f"training CSV is missing feature columns: {', '.join(missing)}")
        rows: list[dict] = []
        labels: list[int] = []
        for raw in reader:
            label = str(raw.get(label_key, "")).strip().lower()
            if label in ("1", "true", "yes", "met", "compliant", "نعم", "مستوفي"):
                y = 1
            elif label in ("0", "false", "no", "not_met", "non_compliant", "لا", "غير مستوفي"):
                y = 0
            else:
                continue
            rows.append({k: raw.get(k) for k in FEATURE_KEYS})
            labels.append(y)
    if not rows:
        raise ValueError("training CSV has no labelled rows")
    return rows, labels


def synthetic_dataset(requirements: list[dict], *, n: int = 4000, seed: int = 42, noise: float = 0.05) -> tuple[list[dict], list[int]]:
    """Generate a *balanced* labelled set of program profiles around the rules.

    Sampling features independently and then labelling by "all rules pass" makes
    compliant rows extremely rare. Instead, half the rows are generated to
    satisfy every rule and half are guaranteed to violate at least one. That
    keeps both classes learnable; real historical labels remain preferable.
    """
    rng = np.random.default_rng(seed)
    rules = [_rule(r) for r in requirements if isinstance(r, dict) and r.get("metric") in FEATURE_KEYS]
    rows: list[dict] = []
    labels: list[int] = []
    for i in range(n):
        label = 1 if i % 2 == 0 else 0
        row = _random_row(rng)

        if label == 1:
            for rule in rules:
                value = _sample_satisfying(rule, rng)
                if value is not None:
                    row[rule["metric"]] = value
            # A rule outside the feature domain cannot be satisfied; do not
            # pretend the profile is compliant in that case.
            if not _satisfies_all(row, rules):
                label = 0

        if label == 0 and _satisfies_all(row, rules):
            # Force at least one violation so the negative class is real.
            for index in rng.permutation(len(rules)):
                rule = rules[int(index)]
                value = _sample_violating(rule, rng)
                if value is not None:
                    row[rule["metric"]] = value
                    break

        if rng.random() < noise:  # label noise keeps the model honest
            label = 1 - label

        rows.append({key: _round_feature(key, row[key]) for key in FEATURE_KEYS})
        labels.append(label)
    return rows, labels


# Plausible domain for each metric; used to sample satisfying/violating profiles.
FEATURE_RANGES: dict[str, tuple[float, float]] = {
    "duration_years": (2.0, 6.0),
    "total_credit_hours": (80.0, 180.0),
    "phd_ratio": (10.0, 100.0),
    "student_faculty_ratio": (4.0, 70.0),
    "pass_rate": (35.0, 100.0),
    "avg_gpa": (1.2, 4.0),
    "attendance_rate": (35.0, 100.0),
    "practical_ratio": (0.0, 70.0),
    "graduation_rate": (20.0, 100.0),
    "courses_count": (15.0, 90.0),
    "full_time_ratio": (20.0, 100.0),
    "avg_experience_years": (0.0, 25.0),
    "publications_per_instructor": (0.0, 15.0),
}

_EPS = 1e-6


def _random_row(rng) -> dict[str, float]:
    return {key: float(rng.uniform(low, high)) for key, (low, high) in FEATURE_RANGES.items()}


def _satisfies_all(row: dict, rules: list[dict]) -> bool:
    return all(
        _compare(row[r["metric"]], r["operator"], r["threshold"], r.get("threshold_max"))
        for r in rules
    )


def _sample_satisfying(rule: dict, rng) -> float | None:
    metric, op = rule["metric"], rule["operator"]
    threshold, threshold_max = rule["threshold"], rule.get("threshold_max")
    low, high = FEATURE_RANGES[metric]

    if op == ">=":
        lo = max(low, threshold)
        return float(rng.uniform(lo, high)) if lo <= high else None
    if op == ">":
        lo = max(low, threshold + _EPS)
        return float(rng.uniform(lo, high)) if lo <= high else None
    if op == "<=":
        hi = min(high, threshold)
        return float(rng.uniform(low, hi)) if low <= hi else None
    if op == "<":
        hi = min(high, threshold - _EPS)
        return float(rng.uniform(low, hi)) if low <= hi else None
    if op == "==":
        return float(threshold) if low <= threshold <= high else None
    if op == "between" and threshold_max is not None:
        lo, hi = max(low, threshold), min(high, threshold_max)
        return float(rng.uniform(lo, hi)) if lo <= hi else None
    return None


def _sample_violating(rule: dict, rng) -> float | None:
    metric, op = rule["metric"], rule["operator"]
    threshold, threshold_max = rule["threshold"], rule.get("threshold_max")
    low, high = FEATURE_RANGES[metric]

    if op == ">=":
        hi = min(high, threshold - _EPS)
        return float(rng.uniform(low, hi)) if low <= hi else None
    if op == ">":
        hi = min(high, threshold)
        return float(rng.uniform(low, hi)) if low <= hi else None
    if op == "<=":
        lo = max(low, threshold + _EPS)
        return float(rng.uniform(lo, high)) if lo <= high else None
    if op == "<":
        lo = max(low, threshold)
        return float(rng.uniform(lo, high)) if lo <= high else None
    if op == "==":
        if threshold - _EPS >= low:
            return float(rng.uniform(low, threshold - _EPS))
        if threshold + _EPS <= high:
            return float(rng.uniform(threshold + _EPS, high))
        return None
    if op == "between" and threshold_max is not None:
        options: list[tuple[float, float]] = []
        if threshold - _EPS >= low:
            options.append((low, threshold - _EPS))
        if threshold_max + _EPS <= high:
            options.append((threshold_max + _EPS, high))
        if not options:
            return None
        lo, hi = options[int(rng.integers(0, len(options)))]
        return float(rng.uniform(lo, hi))
    return None


def _round_feature(key: str, value) -> float:
    number = float(value)
    if key == "courses_count":
        return float(int(round(number)))
    return round(number, 4)



def _rule(raw: dict) -> dict:
    return {
        "metric": raw["metric"],
        "operator": raw.get("operator", ">="),
        "threshold": float(raw.get("threshold", 0)),
        "threshold_max": float(raw["threshold_max"]) if raw.get("threshold_max") is not None else None,
    }


def _compare(value, operator: str, threshold: float, threshold_max: float | None) -> bool:
    if value is None:
        return True  # missing data does not count against a synthetic profile
    value = float(value)
    if operator == ">=":
        return value >= threshold
    if operator == "<=":
        return value <= threshold
    if operator == ">":
        return value > threshold
    if operator == "<":
        return value < threshold
    if operator == "==":
        return abs(value - threshold) < 1e-9
    if operator == "between" and threshold_max is not None:
        return threshold <= value <= threshold_max
    return False


def _clean(value):
    if value is None or value == "":
        return np.nan
    try:
        return float(value)
    except (TypeError, ValueError):
        return np.nan
