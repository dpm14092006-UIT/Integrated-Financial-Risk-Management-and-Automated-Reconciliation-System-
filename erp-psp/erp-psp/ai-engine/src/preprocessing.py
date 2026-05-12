from __future__ import annotations

from collections import Counter

import numpy as np
import polars as pl


def time_split(df: pl.DataFrame):
    df_sorted = df.sort("timestamp")
    n = len(df_sorted)
    return (
        df_sorted[: int(n * 0.70)],
        df_sorted[int(n * 0.70) : int(n * 0.85)],
        df_sorted[int(n * 0.85) :],
    )


def apply_smote(X_train: np.ndarray, y_train: np.ndarray, ratio: float = 0.1):
    try:
        from imblearn.over_sampling import SMOTE

        smote = SMOTE(sampling_strategy=ratio, random_state=42, k_neighbors=5)
        return smote.fit_resample(X_train, y_train)
    except Exception:
        return _fallback_smote(X_train, y_train, ratio=ratio)


def _fallback_smote(X_train: np.ndarray, y_train: np.ndarray, ratio: float) -> tuple[np.ndarray, np.ndarray]:
    counts = Counter(y_train.tolist())
    if len(counts) < 2:
        return X_train, y_train

    minority_label = min(counts, key=counts.get)
    majority_label = max(counts, key=counts.get)
    majority_count = counts[majority_label]
    minority_count = counts[minority_label]
    target_minority = int(round(majority_count * ratio))

    if minority_count >= target_minority:
        return X_train, y_train

    minority_indices = np.flatnonzero(y_train == minority_label)
    if minority_indices.size == 0:
        return X_train, y_train

    needed = target_minority - minority_count
    rng = np.random.default_rng(42)
    synthetic_rows = []
    for _ in range(needed):
        anchor_index = rng.choice(minority_indices)
        neighbor_index = rng.choice(minority_indices)
        anchor = X_train[anchor_index]
        neighbor = X_train[neighbor_index]
        alpha = rng.random()
        synthetic_rows.append(anchor + alpha * (neighbor - anchor))

    X_resampled = np.vstack([X_train, np.asarray(synthetic_rows, dtype=X_train.dtype)])
    y_resampled = np.concatenate([y_train, np.full(needed, minority_label, dtype=y_train.dtype)])
    return X_resampled, y_resampled