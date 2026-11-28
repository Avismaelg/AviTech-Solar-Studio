"""RF-04 / CP-02 — Invoices and consumption series."""

from __future__ import annotations

import pytest

from ases_engine import invoices as invoices_module
from ases_engine.contract import validate_calc_result

HEADER = "previous_reading_date,current_reading_date,energy_kwh,demand_kw,reading_type,tariff_code,charges_total,currency,notes\n"


def _inv(client, pid, start, end, kwh, **kw):
    return client.ok("invoice.add", project_id=pid, previous_reading_date=start, current_reading_date=end,
                     energy_kwh=kwh, **kw)


def _out(result):
    return {o["name"]: o["value"] for o in result["outputs"]}


def _codes(items):
    return [i["code"] for i in items]


def test_cp02_same_period_twice_is_not_summed(client, project):
    pid = project["project_id"]
    _inv(client, pid, "2026-01-05", "2026-02-04", 300)
    err = client.fail("invoice.add", "duplicate_invoice", project_id=pid, previous_reading_date="2026-01-05",
                      current_reading_date="2026-02-04", energy_kwh=300)
    assert err["details"]["existing_invoice_id"]
    result = client.ok("calc.billing_summary", project_id=pid)
    assert _out(result)["total_energy"] == 300
    assert _out(result)["invoice_count"] == 1


def test_cp02_missing_months_are_reported_not_filled(client, project):
    pid = project["project_id"]
    _inv(client, pid, "2026-01-05", "2026-02-04", 300)
    _inv(client, pid, "2026-04-06", "2026-05-06", 330)  # Feb-04 → Apr-06 missing
    result = client.ok("calc.billing_summary", project_id=pid)
    validate_calc_result(result)
    gaps = [w for w in result["warnings"] if w["code"] == "missing_period"]
    assert len(gaps) == 1
    assert gaps[0]["details"] == {"from": "2026-02-04", "to": "2026-04-06", "days": 61}
    out = _out(result)
    assert out["total_energy"] == 630          # nothing invented for the gap
    assert out["covered_days"] == 60
    assert out["span_days"] == 121
    assert out["average_daily_energy"] == pytest.approx(10.5)
    assert result["status"] == "preliminary"


def test_real_days_and_normalized_average(client, project):
    pid = project["project_id"]
    # Contiguous year of 12 invoices with different lengths (real days, not "months").
    dates = ["2025-01-01", "2025-01-31", "2025-03-03", "2025-04-01", "2025-05-02", "2025-06-01", "2025-07-01",
             "2025-08-01", "2025-08-30", "2025-10-01", "2025-10-31", "2025-12-01", "2026-01-01"]
    for start, end in zip(dates, dates[1:]):
        _inv(client, pid, start, end, 365, evidence_id=None)
    out = _out(client.ok("calc.billing_summary", project_id=pid))
    assert out["covered_days"] == 365
    assert out["total_energy"] == 12 * 365
    assert out["average_daily_energy"] == pytest.approx(12.0)
    assert out["normalized_monthly_energy"] == pytest.approx(12.0 * 365.2425 / 12)


def test_overlap_warns_on_entry_and_makes_summary_not_computable(client, project):
    pid = project["project_id"]
    _inv(client, pid, "2026-01-05", "2026-02-04", 300)
    response = client.call("invoice.add", project_id=pid, previous_reading_date="2026-01-20",
                           current_reading_date="2026-02-20", energy_kwh=310)
    assert response["status"] == "ok"
    assert "overlapping_period" in _codes(response["warnings"])
    result = client.ok("calc.billing_summary", project_id=pid)
    assert result["status"] == "not_computable"
    assert result["outputs"] == []
    assert _codes(result["errors"]) == ["overlapping_periods"]


def test_short_history_and_utility_estimate_are_flagged(client, project):
    pid = project["project_id"]
    _inv(client, pid, "2026-01-05", "2026-02-04", 300, reading_type="estimated_by_utility")
    result = client.ok("calc.billing_summary", project_id=pid)
    assert set(_codes(result["warnings"])) == {"utility_estimated_reading", "short_history"}


def test_demand_is_reported_separately(client, project):
    pid = project["project_id"]
    _inv(client, pid, "2026-01-05", "2026-02-04", 300, demand_kw=4.2)
    _inv(client, pid, "2026-02-04", "2026-03-06", 280, demand_kw=5.1)
    assert _out(client.ok("calc.billing_summary", project_id=pid))["max_billed_demand"] == 5.1


def test_no_invoices_is_not_computable(client, project):
    result = client.ok("calc.billing_summary", project_id=project["project_id"])
    assert result["status"] == "not_computable" and result["outputs"] == []


@pytest.mark.parametrize(
    ("kw", "code"),
    [
        ({"previous_reading_date": "2026-02-04", "current_reading_date": "2026-01-05"}, "invalid_invoice"),
        ({"previous_reading_date": "2026-02-30"}, "invalid_invoice"),
        ({"charges_total": 4500.0}, "invalid_invoice"),
        ({"energy_kwh": -1}, "invalid_params"),
        ({"currency": "pesos", "charges_total": 1.0}, "invalid_params"),
    ],
)
def test_invalid_invoices_are_rejected(client, project, kw, code):
    params = dict(project_id=project["project_id"], previous_reading_date="2026-01-05",
                  current_reading_date="2026-02-04", energy_kwh=300)
    params.update(kw)
    client.fail("invoice.add", code, **params)
    assert client.ok("invoice.list", project_id=project["project_id"])["invoices"] == []


def test_invoice_with_available_evidence_has_no_warning(client, project, pdf_file):
    pid = project["project_id"]
    ev = client.ok("evidence.add", project_id=pid, source_path=str(pdf_file), kind="invoice")
    response = client.call("invoice.add", project_id=pid, previous_reading_date="2026-01-05",
                           current_reading_date="2026-02-04", energy_kwh=300, charges_total=4500.0, currency="DOP",
                           tariff_code="BTS1", evidence_id=ev["evidence_id"])
    assert response["status"] == "ok" and response["warnings"] == []
    assert response["data"]["days"] == 30


def test_csv_import_valid_file(client, project, tmp_path):
    path = tmp_path / "facturas.csv"
    path.write_text(HEADER + "2026-01-05,2026-02-04,300,,actual,BTS1,4500.50,DOP,enero\n"
                             "2026-02-04,2026-03-06,280.5,,,,,,\n", encoding="utf-8")
    data = client.ok("invoice.import_csv", project_id=project["project_id"], source_path=str(path))
    assert data["imported"] == 2
    assert [i["energy_kwh"] for i in data["invoices"]] == [300.0, 280.5]
    assert data["invoices"][0]["charges_total"] == 4500.5


def test_csv_import_with_bom_and_required_columns_only(client, project, tmp_path):
    path = tmp_path / "facturas.csv"
    path.write_bytes("﻿previous_reading_date,current_reading_date,energy_kwh\n2026-01-05,2026-02-04,300\n".encode("utf-8"))
    assert client.ok("invoice.import_csv", project_id=project["project_id"], source_path=str(path))["imported"] == 1


@pytest.mark.parametrize(
    ("content", "why"),
    [
        (HEADER + "2026-01-05,2026-02-04,300,,,,,,\n2026-01-05,2026-02-04,300,,,,,,\n", "duplicate inside file"),
        (HEADER + "2026-01-05,2026-02-04,\"300,5\",,,,,,\n", "decimal comma"),
        (HEADER + "2026-01-05,2026-02-04,abc,,,,,,\n", "not a number"),
        (HEADER + "2026-01-05,2026-02-04,300,,,,,,,extra\n", "too many columns"),
        (HEADER + "2026-01-05,2026-02-04,300,,,=CMD(),,,\n", "formula in tariff"),
        ("fecha,kwh\n2026-01-05,300\n", "wrong header"),
        (HEADER, "no rows"),
    ],
)
def test_csv_import_is_all_or_nothing(client, project, tmp_path, content, why):
    pid = project["project_id"]
    path = tmp_path / "facturas.csv"
    if content.startswith(HEADER) and content != HEADER:
        # A valid first row proves that earlier rows are rolled back too.
        content = HEADER + "2025-12-05,2026-01-05,290,,,,,,\n" + content.removeprefix(HEADER)
    path.write_text(content, encoding="utf-8")
    client.fail("invoice.import_csv", "invalid_file", project_id=pid, source_path=str(path))
    assert client.ok("invoice.list", project_id=pid)["invoices"] == [], why


def test_csv_errors_report_line_numbers(client, project, tmp_path):
    path = tmp_path / "facturas.csv"
    path.write_text(HEADER + "2026-01-05,2026-02-04,300,,,,,,\n2026-02-04,2026-03-06,xx,,,,,,\n", encoding="utf-8")
    err = client.fail("invoice.import_csv", "invalid_file", project_id=project["project_id"], source_path=str(path))
    assert [r["line"] for r in err["details"]["rows"]] == [3]


def test_csv_rejects_non_utf8_wrong_extension_and_oversize(client, project, tmp_path, monkeypatch):
    pid = project["project_id"]
    latin = tmp_path / "latin.csv"
    latin.write_bytes((HEADER + "2026-01-05,2026-02-04,300,,,,,,año\n").encode("latin-1"))
    client.fail("invoice.import_csv", "invalid_file", project_id=pid, source_path=str(latin))
    txt = tmp_path / "facturas.txt"
    txt.write_text(HEADER, encoding="utf-8")
    client.fail("invoice.import_csv", "invalid_file", project_id=pid, source_path=str(txt))
    monkeypatch.setattr(invoices_module, "MAX_CSV_BYTES", 10)
    big = tmp_path / "big.csv"
    big.write_text(HEADER, encoding="utf-8")
    client.fail("invoice.import_csv", "invalid_file", project_id=pid, source_path=str(big))


def test_duplicate_project_copies_invoices(client, project):
    _inv(client, project["project_id"], "2026-01-05", "2026-02-04", 300)
    dup = client.ok("project.duplicate", project_id=project["project_id"])
    assert len(client.ok("invoice.list", project_id=dup["project_id"])["invoices"]) == 1
