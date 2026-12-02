"""Data loading, validation, cleaning, notes, and dashboard metrics."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

FIELDS = {"date", "service", "region", "requests", "errors", "p95_ms", "cost_usd"}
INT_FIELDS = ("requests", "errors")


def _note(day: str | None, service: str | None, field: str, problem: str, action: str) -> dict[str, Any]:
    return {"date": day, "service": service, "field": field, "problem": problem, "action": action}


def _valid_row(row: Any) -> tuple[dict[str, Any] | None, str | None, str | None]:
    if not isinstance(row, dict):
        return None, "row must be a JSON object", None
    if set(row) != FIELDS:
        missing, extra = sorted(FIELDS - set(row)), sorted(set(row) - FIELDS)
        return None, f"row shape invalid (missing={missing}, extra={extra})", None

    day, service, region = row["date"], row["service"], row["region"]
    if not isinstance(day, str):
        return None, "date must be an ISO date string", None
    try:
        date.fromisoformat(day)
    except ValueError:
        return None, "date must be a valid ISO date", None
    if not isinstance(service, str) or not service.strip():
        return None, "service must be a non-empty string", None
    if not isinstance(region, str) or not region.strip():
        return None, "region must be a non-empty string", None
    for field in INT_FIELDS:
        # bool is a subclass of int but is not a valid count.
        if isinstance(row[field], bool) or not isinstance(row[field], int) or row[field] < 0:
            return None, f"{field} must be a non-negative integer", None

    p95 = row["p95_ms"]
    if p95 is not None and (isinstance(p95, bool) or not isinstance(p95, (int, float)) or not math.isfinite(p95) or p95 < 0):
        return None, "p95_ms must be null or a finite non-negative number", None
    try:
        cost = float(row["cost_usd"])
    except (TypeError, ValueError, OverflowError):
        return None, "cost_usd must be numeric", None
    if not math.isfinite(cost):
        return None, "cost_usd must be finite", None

    cleaned = dict(row)
    cleaned["service"] = service.strip().lower()
    cleaned["region"] = region.strip()
    cleaned["p95_ms"] = float(p95) if p95 is not None else None
    cleaned["cost_usd"] = cost
    return cleaned, None, service.strip()


def load_usage(path: str | Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load and clean a JSON array, returning rows and audit notes."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Unable to read usage data at {path}: {exc}") from exc
    if not isinstance(raw, list):
        raise ValueError("Usage data must be a JSON array")

    rows: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    candidates: list[tuple[dict[str, Any], str]] = []
    for index, value in enumerate(raw):
        row, error, source_service = _valid_row(value)
        if error:
            day = value.get("date") if isinstance(value, dict) and isinstance(value.get("date"), str) else None
            svc = value.get("service") if isinstance(value, dict) and isinstance(value.get("service"), str) else None
            notes.append(_note(day, svc.lower() if svc else None, "row", f"Unparseable row at index {index}: {error}", "Skipped the row"))
            continue

        assert row is not None
        if row["cost_usd"] < 0:
            notes.append(_note(row["date"], row["service"], "cost_usd", "Negative cost", "Set cost to null; excluded it from cost figures"))
            row["cost_usd"] = None
        if row["p95_ms"] is None:
            notes.append(_note(row["date"], row["service"], "p95_ms", "Latency value is null", "Kept the row and excluded latency from latency figures"))

        candidates.append((row, source_service or row["service"]))

    canonical_pairs = {
        (row["date"], row["service"])
        for row, source_service in candidates
        if source_service == row["service"]
    }
    kept_candidates: list[dict[str, Any]] = []
    for row, source_service in candidates:
        pair = (row["date"], row["service"])
        if source_service != row["service"] and pair in canonical_pairs:
            notes.append(_note(
                row["date"], row["service"], "service",
                f"Service name '{source_service}' conflicts with '{row['service']}' on the same date",
                "Set the row aside; did not guess which service it belongs to",
            ))
            continue
        kept_candidates.append(row)

    seen: set[tuple[Any, ...]] = set()
    for row in kept_candidates:
        fingerprint = tuple(row[field] for field in sorted(FIELDS))
        if fingerprint in seen:
            notes.append(_note(row["date"], row["service"], "row", "Exact duplicate row", "Kept one copy and skipped this duplicate"))
            continue
        seen.add(fingerprint)
        rows.append(row)

    add_missing_pair_notes(rows, notes)
    return rows, notes


def add_missing_pair_notes(rows: list[dict[str, Any]], notes: list[dict[str, Any]]) -> None:
    """Add notes for absent service/day pairs in the observed date range."""
    if not rows:
        return
    days = [date.fromisoformat(row["date"]) for row in rows]
    start, end = min(days), max(days)
    services = sorted({row["service"] for row in rows})
    present = {(row["date"], row["service"]) for row in rows}
    existing_missing = {(n["date"], n["service"]) for n in notes if n["field"] == "record" and n["problem"] == "Missing (date, service) pair"}
    day = start
    while day <= end:
        ds = day.isoformat()
        for service in services:
            pair = (ds, service)
            if pair not in present and pair not in existing_missing:
                notes.append(_note(ds, service, "record", "Missing (date, service) pair", "Kept the date missing; did not infer values"))
        day += timedelta(days=1)


def _sum_known(rows: list[dict[str, Any]], field: str) -> float | int | None:
    vals = [r[field] for r in rows if r[field] is not None]
    return sum(vals) if vals else None


def _mean_known(rows: list[dict[str, Any]], field: str) -> float | None:
    vals = [r[field] for r in rows if r[field] is not None]
    return sum(vals) / len(vals) if vals else None


def _percent_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous == 0:
        return None
    return (current - previous) / previous * 100


def summarize(rows: list[dict[str, Any]], service: str | None = None,
              start: date | None = None, end: date | None = None,
              as_of: date | None = None) -> dict[str, Any]:
    """Build per-service KPI values and equal-length immediately prior comparisons."""
    if not rows:
        return {"as_of": None, "period": {"from": None, "to": None}, "comparison_period": {"from": None, "to": None}, "services": []}
    latest = max(date.fromisoformat(r["date"]) for r in rows)
    as_of = min(as_of, latest) if as_of else latest
    selected_end = min(end, as_of) if end else as_of
    selected_start = start if start else selected_end - timedelta(days=6)
    if selected_start > selected_end:
        raise ValueError("from date must be on or before to date")
    span = (selected_end - selected_start).days + 1
    previous_end = selected_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=span - 1)

    selected_services = sorted({r["service"] for r in rows if service is None or r["service"] == service.strip().lower()})
    result = []
    for svc in selected_services:
        curr = [r for r in rows if r["service"] == svc and selected_start <= date.fromisoformat(r["date"]) <= selected_end]
        prev = [r for r in rows if r["service"] == svc and previous_start <= date.fromisoformat(r["date"]) <= previous_end]

        def metrics(group: list[dict[str, Any]]) -> tuple[float | None, float | None, float | None]:
            requests = _sum_known(group, "requests") or 0
            errors = _sum_known(group, "errors") or 0
            err_rate = errors / requests if requests else None
            p95 = _mean_known(group, "p95_ms")
            costs = [r["cost_usd"] for r in group if r["cost_usd"] is not None]
            cost_rate = sum(costs) / requests * 1000 if costs and requests else None
            return err_rate, p95, cost_rate

        cm, pm = metrics(curr), metrics(prev)
        result.append({
            "service": svc,
            "errors_per_request": {"value": cm[0], "change_pct": _percent_change(cm[0], pm[0])},
            "p95_ms": {"value": cm[1], "change_pct": _percent_change(cm[1], pm[1])},
            "cost_per_1k_requests": {"value": cm[2], "change_pct": _percent_change(cm[2], pm[2])},
        })
    return {
        "as_of": as_of.isoformat(),
        "period": {"from": selected_start.isoformat(), "to": selected_end.isoformat()},
        "comparison_period": {"from": previous_start.isoformat(), "to": previous_end.isoformat()},
        "services": result,
    }


def filter_usage(rows: list[dict[str, Any]], service: str | None = None,
                 start: date | None = None, end: date | None = None) -> list[dict[str, Any]]:
    if start and end and start > end:
        raise ValueError("from date must be on or before to date")
    normalized = service.strip().lower() if service else None
    return [r for r in rows if (normalized is None or r["service"] == normalized)
            and (start is None or date.fromisoformat(r["date"]) >= start)
            and (end is None or date.fromisoformat(r["date"]) <= end)]
