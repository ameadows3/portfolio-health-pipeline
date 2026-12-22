"""Compare the model's query result with the expected (gold) result.

This is "execution accuracy", the usual way text-to-SQL is scored: the SQL text
can differ, but running it must return the same answer.

Rules (kept lenient on presentation, strict on values):
  * Same number of rows.
  * Each expected column must match some column in the model's result
    (names are ignored; extra columns in the model's result are fine).
  * Row order is ignored.
  * Numbers match within 0.5% relative tolerance, so float noise does not
    count as wrong. A fraction stated as a percent (0.053 vs 5.3) also counts.
  * Text matches case-insensitively, ignoring surrounding spaces.
"""

from __future__ import annotations

import math
from decimal import Decimal
from itertools import permutations

REL_TOL = 0.005


def _is_num(v) -> bool:
    return isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)


def _values_equal(a, b, scale: float = 1.0) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if _is_num(a) and _is_num(b):
        a, b = float(a) * scale, float(b)
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=1e-9)
    return str(a).strip().lower() == str(b).strip().lower()


def _sort_key(v):
    if v is None:
        return (0, "")
    if _is_num(v):
        return (1, float(v))
    return (2, str(v).strip().lower())


def _column_matches(exp_vals: list, pred_vals: list) -> float | None:
    """Return the scale (1 or 100) at which the two columns match as multisets, else None."""
    e = sorted(exp_vals, key=_sort_key)
    p = sorted(pred_vals, key=_sort_key)
    for scale in (1.0, 100.0):
        if all(_values_equal(x, y, scale) for x, y in zip(e, p)):
            return scale
    return None


def results_match(exp_cols: list[str], exp_rows: list[tuple], pred_cols: list[str], pred_rows: list[tuple]) -> bool:
    if len(exp_rows) != len(pred_rows):
        return False
    if not exp_rows:
        return True
    n_exp, n_pred = len(exp_cols), len(pred_cols)
    if n_pred < n_exp:
        return False

    exp_by_col = [[r[j] for r in exp_rows] for j in range(n_exp)]
    pred_by_col = [[r[k] for r in pred_rows] for k in range(n_pred)]

    # Candidate predicted columns for each expected column (column-wise multiset match).
    candidates = []
    for j in range(n_exp):
        cands = [(k, s) for k in range(n_pred) if (s := _column_matches(exp_by_col[j], pred_by_col[k])) is not None]
        if not cands:
            return False
        candidates.append(cands)

    # Try column assignments (tiny in practice), then check whole rows line up,
    # so two columns that each match on their own but are paired wrongly still fail.
    for perm in permutations(range(n_pred), n_exp):
        scales = []
        for j, k in enumerate(perm):
            match = next((s for kk, s in candidates[j] if kk == k), None)
            if match is None:
                break
            scales.append(match)
        else:
            exp_sorted = sorted(exp_rows, key=lambda r: [_sort_key(v) for v in r])
            proj = [tuple(r[k] for k in perm) for r in pred_rows]
            # Sort predicted rows using the same keys, scaled back for comparability.
            proj_sorted = sorted(
                proj,
                key=lambda r: [_sort_key(v / s if _is_num(v) and s != 1 else v) for v, s in zip(r, scales)],
            )
            if all(
                _values_equal(e, p, s)
                for er, pr in zip(exp_sorted, proj_sorted)
                for e, p, s in zip(er, pr, scales)
            ):
                return True
    return False
