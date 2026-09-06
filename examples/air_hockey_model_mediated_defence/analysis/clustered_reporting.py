"""Conditional shot-cluster bootstrap for repeated, paired catalogue outcomes.

This report-only helper keeps every scenario belonging to a sampled shot. The
mean is a ratio of scenario sums to scenario counts, including when shots have
unequal numbers of scenarios. It makes no independent-binomial assumption.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from numbers import Real
from typing import Any


class ClusteredReportingError(ValueError):
    """Invalid or incompletely paired reporting inputs."""


LIMITATIONS = (
    "Conditional sensitivity to the selected shot mix, with all repeated "
    "scenarios kept within shot; this does not model provider-queue variability "
    "or establish a universal population confidence interval. A degenerate "
    "empirical interval does not establish zero failure probability."
)


def _identity(row: Mapping[str, Any], key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value:
        raise ClusteredReportingError(f"{key} must be a non-empty string")
    return value


def _value(row: Mapping[str, Any], key: str) -> float:
    value = row.get(key)
    if not isinstance(value, Real) or not math.isfinite(float(value)):
        raise ClusteredReportingError(f"{key} must be finite numeric data")
    return float(value)


def _quantile(ordered: Sequence[float], probability: float) -> float:
    location = (len(ordered) - 1) * probability
    low = int(math.floor(location))
    high = int(math.ceil(location))
    return ordered[low] + (ordered[high] - ordered[low]) * (location - low)


def cluster_bootstrap_mean(
    rows: Sequence[Mapping[str, Any]],
    *,
    cluster_key: str = "shot_id",
    value_key: str = "value",
    confidence: float = 0.95,
    samples: int = 10000,
    seed: int = 20260906,
) -> dict[str, Any]:
    """Resample shots uniformly; each draw carries all that shot's scenarios."""
    if not rows or not 0.0 < confidence < 1.0:
        raise ClusteredReportingError("non-empty rows and valid confidence required")
    if isinstance(samples, bool) or not isinstance(samples, int) or samples < 100:
        raise ClusteredReportingError("at least 100 integer bootstrap samples required")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ClusteredReportingError("bootstrap seed must be an integer")
    groups: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        groups[_identity(row, cluster_key)].append(_value(row, value_key))
    if len(groups) < 2:
        raise ClusteredReportingError("at least two shot clusters required")
    # Canonical order makes results invariant to file discovery/input row order.
    totals = [(math.fsum(sorted(groups[key])), len(groups[key])) for key in sorted(groups)]
    size = len(totals)
    generator = random.Random(seed)
    means = []
    for _ in range(samples):
        selected = [totals[generator.randrange(size)] for _ in range(size)]
        means.append(math.fsum(total for total, _ in selected) / sum(count for _, count in selected))
    means.sort()
    tail = (1.0 - confidence) / 2.0
    lower, upper = _quantile(means, tail), _quantile(means, 1.0 - tail)
    return {
        "method": "shot_cluster_percentile_bootstrap",
        "confidence": confidence,
        "samples": samples,
        "seed": seed,
        "cluster_count": size,
        "row_count": len(rows),
        "estimate": math.fsum(total for total, _ in totals) / len(rows),
        "lower": lower,
        "upper": upper,
        "weighting": "scenario-weighted ratio of sums; uniform shot resampling",
        "resampling_unit": cluster_key,
        "rows_per_cluster": dict(sorted((key, len(value)) for key, value in groups.items())),
        "degenerate_empirical_interval": lower == upper,
        "limitations": LIMITATIONS,
    }


def paired_cluster_bootstrap(
    rows: Sequence[Mapping[str, Any]],
    *,
    reference_policy: str,
    comparison_policy: str,
    cluster_key: str = "shot_id",
    pair_key: str = "pair_id",
    policy_key: str = "policy",
    value_key: str = "value",
    confidence: float = 0.95,
    samples: int = 10000,
    seed: int = 20260906,
) -> dict[str, Any]:
    """Validate pairing and resample comparison-minus-reference differences.

    Rows for other policies may be supplied and are ignored. Every selected pair
    must have exactly one row for each policy, with the same shot identity.
    """
    if not reference_policy or not comparison_policy or reference_policy == comparison_policy:
        raise ClusteredReportingError("distinct non-empty policies required")
    groups: dict[str, dict[str, Mapping[str, Any]]] = defaultdict(dict)
    for row in rows:
        policy = _identity(row, policy_key)
        if policy not in (reference_policy, comparison_policy):
            continue
        pair = _identity(row, pair_key)
        if policy in groups[pair]:
            raise ClusteredReportingError(f"duplicate policy {policy} in pair {pair}")
        groups[pair][policy] = row
    differences = []
    for pair, group in sorted(groups.items()):
        if set(group) != {reference_policy, comparison_policy}:
            raise ClusteredReportingError(f"incomplete policy pairing: {pair}")
        reference, comparison = group[reference_policy], group[comparison_policy]
        shot = _identity(reference, cluster_key)
        if shot != _identity(comparison, cluster_key):
            raise ClusteredReportingError(f"shot mismatch in pair {pair}")
        differences.append({cluster_key: shot, "value": _value(comparison, value_key) - _value(reference, value_key)})
    result = cluster_bootstrap_mean(
        differences, cluster_key=cluster_key, confidence=confidence, samples=samples, seed=seed,
    )
    result.update({
        "method": "paired_shot_cluster_percentile_bootstrap",
        "reference_policy": reference_policy,
        "comparison_policy": comparison_policy,
        "contrast": "comparison minus reference",
        "pair_count": len(differences),
    })
    return result
