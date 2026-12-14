"""Offline tests for XBRL gold-value selection in eval/build_gold.py."""

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "build_gold", Path(__file__).resolve().parents[1] / "eval" / "build_gold.py"
)
build_gold = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_gold)


def row(val, start, end, fy=2026, form="10-K", fp="FY"):
    return {"val": val, "start": start, "end": end, "fy": fy, "form": form, "fp": fp,
            "accn": "0000000000-26-000001", "filed": "2026-10-30"}


def facts(tag, unit, rows):
    return {"facts": {"us-gaap": {tag: {"units": {unit: rows}}}}}


def test_picks_current_year_not_comparatives_or_quarters():
    rows = [
        row(300, "2023-10-01", "2024-09-28"),          # comparative, same fy tag
        row(400, "2024-09-29", "2025-09-27"),          # comparative, same fy tag
        row(110, "2026-06-28", "2026-09-26"),          # a quarter
        row(500, "2025-09-28", "2026-09-26"),          # current year
        row(999, "2025-09-28", "2026-09-26", form="10-Q"),
    ]
    got = build_gold.xbrl_fact(facts("Revenues", "USD", rows), ["Missing", "Revenues"], "duration", 2026)
    assert (got["value"], got["xbrl_tag"], got["period_end"]) == (500, "Revenues", "2026-09-26")


def test_instant_values_use_latest_balance_sheet_date():
    rows = [row(1, None, "2025-09-27"), row(2, None, "2026-09-26")]
    for r in rows:
        del r["start"]
    assert build_gold.xbrl_fact(facts("Assets", "USD", rows), ["Assets"], "instant", 2026)["value"] == 2


def test_conflicting_values_abort():
    rows = [row(1, "2025-09-28", "2026-09-26"), row(2, "2025-09-28", "2026-09-26")]
    with pytest.raises(ValueError):
        build_gold.xbrl_fact(facts("Revenues", "USD", rows), ["Revenues"], "duration", 2026)


def test_text_form_matches_filing_tables():
    assert build_gold.text_form(478_834_000_000, "USD") == "478,834"
    assert build_gold.text_form(4.9, "USD/shares") == "4.90"
    with pytest.raises(ValueError):
        build_gold.text_form(1_500_000.5, "USD")
