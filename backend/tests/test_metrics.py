import json
from datetime import date

import pytest

from backend.app.metrics import filter_usage, load_usage, summarize


def row(**overrides):
    result = {"date": "2026-10-01", "service": "payments-api", "region": "ap-south-1",
              "requests": 1000, "errors": 10, "p95_ms": 100, "cost_usd": "2.50"}
    result.update(overrides)
    return result


def read(tmp_path, records):
    path = tmp_path / "data.json"
    path.write_text(json.dumps(records), encoding="utf-8")
    return load_usage(path)


def test_validates_row_shape_and_types_and_skips_invalid(tmp_path):
    records = [row(), row(requests=True), row(errors=-1), row(p95_ms="slow"),
               row(date="not-a-date"), row(extra="nope"), ["not", "object"]]
    rows, notes = read(tmp_path, records)
    assert len(rows) == 1
    assert rows[0]["cost_usd"] == 2.5
    assert len(notes) == 6
    assert all(n["action"] == "Skipped the row" for n in notes)


@pytest.mark.parametrize("cost", ["not-cost", "NaN", "Infinity"])
def test_unparseable_or_nonfinite_cost_skips_row(tmp_path, cost):
    rows, notes = read(tmp_path, [row(cost_usd=cost)])
    assert rows == []
    assert notes[0]["field"] == "row"


def test_cost_is_coerced_and_negative_cost_is_null_with_note(tmp_path):
    rows, notes = read(tmp_path, [row(), row(date="2026-10-02", cost_usd=-1)])
    assert rows[0]["cost_usd"] == 2.5
    assert rows[1]["cost_usd"] is None
    assert any(n["field"] == "cost_usd" and n["date"] == "2026-10-02" for n in notes)


def test_exact_duplicate_keeps_one_and_adds_note(tmp_path):
    rows, notes = read(tmp_path, [row(), row()])
    assert len(rows) == 1
    assert sum(n["problem"] == "Exact duplicate row" for n in notes) == 1


def test_null_latency_kept_and_not_zero(tmp_path):
    rows, notes = read(tmp_path, [row(p95_ms=None)])
    assert len(rows) == 1 and rows[0]["p95_ms"] is None
    assert any(n["field"] == "p95_ms" for n in notes)
    result = summarize(rows, as_of=date(2026, 10, 1))
    assert result["services"][0]["p95_ms"]["value"] is None


def test_missing_date_service_pairs_not_filled(tmp_path):
    rows, notes = read(tmp_path, [row(date="2026-10-01", service="A"),
                                   row(date="2026-10-03", service="A"),
                                   row(date="2026-10-02", service="B")])
    missing = {(n["date"], n["service"]) for n in notes if n["field"] == "record"}
    assert missing == {("2026-10-01", "b"), ("2026-10-02", "a"), ("2026-10-03", "b")}
    assert len(rows) == 3


def test_service_names_normalized_for_grouping(tmp_path):
    rows, _ = read(tmp_path, [row(service="Payments-API"), row(date="2026-10-02", service="payments-api")])
    assert {r["service"] for r in rows} == {"payments-api"}


def test_wrongly_named_collision_is_set_aside_and_not_attributed(tmp_path):
    rows, notes = read(tmp_path, [
        row(service="payments-api", requests=1000),
        row(service="Payments-API", requests=9000),
    ])
    assert len(rows) == 1
    assert rows[0]["requests"] == 1000
    collision = [note for note in notes if note["field"] == "service"]
    assert len(collision) == 1
    assert "Payments-API" in collision[0]["problem"]
    assert "Set the row aside" in collision[0]["action"]


def test_summary_metrics_and_previous_period_changes():
    rows = [
        {"date": "2026-10-01", "service": "a", "requests": 100, "errors": 10, "p95_ms": 100, "cost_usd": 1.0},
        {"date": "2026-10-02", "service": "a", "requests": 100, "errors": 20, "p95_ms": 200, "cost_usd": None},
    ]
    result = summarize(rows, start=date(2026, 10, 2), end=date(2026, 10, 2))
    metric = result["services"][0]
    assert metric["errors_per_request"]["value"] == 0.2
    assert metric["p95_ms"]["value"] == 200
    assert metric["cost_per_1k_requests"]["value"] is None
    assert result["as_of"] == "2026-10-02"


def test_percent_change_zero_previous_is_none():
    rows = [
        {"date": "2026-10-01", "service": "a", "requests": 100, "errors": 0, "p95_ms": 100, "cost_usd": 1.0},
        {"date": "2026-10-02", "service": "a", "requests": 100, "errors": 10, "p95_ms": 200, "cost_usd": 2.0},
    ]
    result = summarize(rows, start=date(2026, 10, 2), end=date(2026, 10, 2))
    assert result["services"][0]["errors_per_request"]["change_pct"] is None


def test_filter_and_invalid_date_order():
    rows = [{"date": "2026-10-02", "service": "a"}, {"date": "2026-10-03", "service": "b"}]
    assert filter_usage(rows, service="A", start=date(2026, 10, 1))[0]["service"] == "a"
    with pytest.raises(ValueError):
        filter_usage(rows, start=date(2026, 10, 4), end=date(2026, 10, 1))


def test_bad_json_root_and_file_raise(tmp_path):
    path = tmp_path / "root.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="array"):
        load_usage(path)
    with pytest.raises(ValueError, match="Unable to read"):
        load_usage(tmp_path / "missing.json")
