"""Etapa 3 — RF-18: economic evaluation. Tariffs and prices here are TEST DATA, not real RD tariffs."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from ases_engine.contract import validate_calc_result
from ases_engine.economics import irr, monthly_bill, npv, payback
from test_stage2 import _out
from test_stage3b import TEST_BATTERY, _balance, _battery, setup  # noqa: F401 — fixture reused

TEST_TARIFF = {  # TEST DATA — invented numbers for the tests, not a published tariff
    "name": "Tarifa de prueba", "source": "Datos de prueba (tests)", "valid_from": "2020-01-01", "valid_to": None,
    "validity_confirmed": True, "currency": "DOP", "block_mode": "incremental",
    "energy_blocks": [{"up_to_kwh": 200, "price_per_kwh": 5.0}, {"up_to_kwh": 300, "price_per_kwh": 10.0},
                      {"up_to_kwh": None, "price_per_kwh": 20.0}],
    "fixed_charge_per_month": 100.0,
}


def _econ(client, pid, **kw):
    params = dict(project_id=pid, currency="DOP", horizon_years=10, discount_rate_percent=10,
                  capex_items=[{"description": "Sistema", "amount": 100000, "source": "Cotización de prueba"}])
    params.update(kw)
    return client.ok("calc.economics", **params)


# --- pure functions, checked by hand -----------------------------------------------------------------

@pytest.mark.parametrize(("mode", "energy", "bill"), [
    ("incremental", 350, 100 + 200 * 5 + 100 * 10 + 50 * 20),  # 3100 (limits are cumulative: 200, 300, rest)
    ("incremental", 800, 100 + 200 * 5 + 100 * 10 + 500 * 20),  # 12100
    ("incremental", 0, 100),                                     # fixed charge only
    ("whole_consumption", 350, 100 + 350 * 20),                 # 7100: 350 kWh falls in the third block
    ("whole_consumption", 250, 100 + 250 * 10),                 # 2600
    ("whole_consumption", 150, 100 + 150 * 5),                  # 850
])
def test_monthly_bill_by_hand(mode, energy, bill):
    assert monthly_bill(energy, {**TEST_TARIFF, "block_mode": mode}) == pytest.approx(bill)


def test_npv_irr_and_payback_by_hand():
    flows = [-100000] + [20000] * 10
    annuity = (1 - 1.1 ** -10) / 0.1                               # 6.144567
    assert npv(0.10, flows) == pytest.approx(-100000 + 20000 * annuity)
    assert npv(irr(flows), flows) == pytest.approx(0, abs=1e-6)
    assert irr(flows) == pytest.approx(0.15098, abs=1e-4)
    assert payback(flows) == pytest.approx(5.0)
    assert payback([-100000, 30000, 30000, 30000, 30000]) == pytest.approx(3 + 10000 / 30000)
    assert payback([-100000] + [1000] * 5) is None
    assert irr([-100, -50]) is None and irr([100, -50, 50]) is None
    assert payback([0, 10]) == 0.0


# --- declared savings ---------------------------------------------------------------------------------

def test_acceptance_investment_100000_and_savings_20000_pay_back_in_5_years(client, project):
    result = _econ(client, project["project_id"], savings_basis="declared", declared_annual_savings=20000,
                   declared_savings_source="Ahorro de prueba (ERS RF-18)")
    validate_calc_result(result)
    o = _out(result)
    assert o["simple_payback"] == 5.0
    assert o["capex_total"] == 100000 and o["year1_savings"] == 20000
    assert o["npv"] == pytest.approx(22891.34, abs=0.01)
    assert o["irr"] == pytest.approx(15.098, abs=1e-2)
    assert o["discounted_payback"] > 5
    assert result["status"] == "preliminary"
    assert len(result["details"]["cash_flows"]) == 11


def test_om_and_replacements_reduce_cash_flow(client, project):
    pid = project["project_id"]
    base = dict(savings_basis="declared", declared_annual_savings=20000, declared_savings_source="Prueba")
    result = _econ(client, pid, om_annual=1000, om_escalation_percent=0,
                   replacements=[{"year": 6, "amount": 15000, "description": "Inversor"}], **base)
    flows = [r["cash_flow"] for r in result["details"]["cash_flows"]]
    assert flows[1] == 19000 and flows[6] == 19000 - 15000
    bad = _econ(client, pid, replacements=[{"year": 12, "amount": 1, "description": "Batería"}], **base)
    assert bad["errors"][0]["code"] == "replacement_outside_horizon"


def test_savings_never_recovered_has_no_payback_and_irr_is_undefined(client, project):
    result = _econ(client, project["project_id"], savings_basis="declared", declared_annual_savings=-10,
                   declared_savings_source="Prueba")
    codes = {w["code"] for w in result["warnings"]}
    assert {"irr_undefined", "no_payback"} <= codes
    assert "simple_payback" not in _out(result) and "irr" not in _out(result)


@pytest.mark.parametrize("kw", [{}, {"declared_annual_savings": 5000}, {"declared_savings_source": "x"}])
def test_declared_savings_need_amount_and_source(client, project, kw):
    result = _econ(client, project["project_id"], savings_basis="declared", **kw)
    assert result["errors"][0]["code"] == "missing_savings"


def test_escalation_needs_a_source_and_raises_later_savings(client, project):
    pid = project["project_id"]
    common = dict(savings_basis="declared", declared_annual_savings=20000, declared_savings_source="Prueba")
    assert _econ(client, pid, tariff_escalation_percent=3, **common)["errors"][0]["code"] == "missing_source"
    result = _econ(client, pid, tariff_escalation_percent=3, escalation_source="Prueba", **common)
    savings = [r["savings"] for r in result["details"]["cash_flows"][1:]]
    assert savings[1] == pytest.approx(20600) and savings[0] == 20000


def test_capex_without_quotes_is_flagged(client, project):
    result = _econ(client, project["project_id"], capex_items=[{"description": "Equipos", "amount": 1000}],
                   savings_basis="declared", declared_annual_savings=500, declared_savings_source="Prueba")
    assert any(w["code"] == "capex_without_quotes" for w in result["warnings"])


def test_sensitivity_moves_npv_in_the_expected_direction(client, project):
    result = _econ(client, project["project_id"], savings_basis="declared", declared_annual_savings=20000,
                   declared_savings_source="Prueba")
    sens = {(s["variable"], s.get("change_percent", s.get("change_points"))): s["npv"]
            for s in result["details"]["sensitivity"]}
    base = _out(result)["npv"]
    assert sens[("tariff_or_savings", 20)] > base > sens[("tariff_or_savings", -20)]
    assert sens[("capex", 20)] < base < sens[("capex", -20)]
    assert sens[("discount_rate", 2.0)] < base < sens[("discount_rate", -2.0)]


# --- tariff on the energy balance ---------------------------------------------------------------------

def test_acceptance_unknown_tariff_blocks_monetary_savings(client, setup):
    s = setup("on_grid")
    bal = _balance(client, s)
    result = _econ(client, s["pid"], savings_basis="tariff", balance_run_id=bal["run_id"])
    assert result["status"] == "not_computable" and result["outputs"] == []
    assert result["errors"][0]["code"] == "tariff_unknown"


def test_tariff_savings_follow_the_monthly_bills(client, setup):
    s = setup("on_grid")
    bal = _balance(client, s)
    result = _econ(client, s["pid"], savings_basis="tariff", balance_run_id=bal["run_id"], tariff=TEST_TARIFF)
    validate_calc_result(result)
    o = _out(result)
    months = bal["details"]["monthly"]
    assert len(months) == 12
    expected_base = sum(monthly_bill(m["base_import_kwh"], TEST_TARIFF) for m in months)
    expected_sys = sum(monthly_bill(m["grid_import_kwh"], TEST_TARIFF) for m in months)
    assert o["year1_base_cost"] == pytest.approx(expected_base, abs=0.1)
    assert o["year1_system_cost"] == pytest.approx(expected_sys, abs=0.1)
    assert o["year1_savings"] == pytest.approx(expected_base - expected_sys, abs=0.1)
    assert o["year1_export_value"] == 0
    assert any(w["code"] == "export_not_valued" for w in result["warnings"])   # no export rule → not valued
    # January: 31 d × 24 kWh = 744 kWh, all imported in the base case: 100 + 200·5 + 100·10 + 444·20 = 10980
    jan = next(m for m in result["details"]["monthly_year1"] if m["period"] == "01")
    assert jan["base_import_kwh"] == pytest.approx(744) and jan["base_bill"] == pytest.approx(100 + 1000 + 1000 + 444 * 20)


def test_export_is_valued_only_with_a_declared_rule(client, setup):
    s = setup("on_grid")
    bal = _balance(client, s)
    exported = _out(bal)["grid_export"]
    common = dict(savings_basis="tariff", balance_run_id=bal["run_id"], tariff=TEST_TARIFF)
    missing = _econ(client, s["pid"], export_compensation={"mode": "price_per_kwh", "price_per_kwh": 3}, **common)
    assert missing["errors"][0]["code"] == "missing_export_rule"
    valued = _econ(client, s["pid"], export_compensation={"mode": "price_per_kwh", "price_per_kwh": 3,
                                                          "source": "Regla de prueba"}, **common)
    assert _out(valued)["year1_export_value"] == pytest.approx(exported * 3, abs=0.5)


def test_degradation_needs_source_and_lowers_later_savings(client, setup):
    s = setup("on_grid")
    bal = _balance(client, s)
    common = dict(savings_basis="tariff", balance_run_id=bal["run_id"], tariff=TEST_TARIFF)
    assert _econ(client, s["pid"], degradation_percent_per_year=0.5, **common)["errors"][0]["code"] == "missing_source"
    result = _econ(client, s["pid"], degradation_percent_per_year=0.5, degradation_source="Garantía de prueba", **common)
    savings = [r["savings"] for r in result["details"]["cash_flows"][1:]]
    assert savings[0] > savings[1] > savings[-1]


@pytest.mark.parametrize(("tariff", "code"), [
    ({**TEST_TARIFF, "currency": "USD"}, "currency_mismatch"),
    ({**TEST_TARIFF, "source": " "}, "missing_source"),
    ({**TEST_TARIFF, "energy_blocks": [{"up_to_kwh": 200, "price_per_kwh": 5}]}, "invalid_tariff"),
    ({**TEST_TARIFF, "energy_blocks": [{"up_to_kwh": None, "price_per_kwh": 5}, {"up_to_kwh": None, "price_per_kwh": 6}]},
     "invalid_tariff"),
    ({**TEST_TARIFF, "energy_blocks": [{"up_to_kwh": 300, "price_per_kwh": 5}, {"up_to_kwh": 200, "price_per_kwh": 6},
                                       {"up_to_kwh": None, "price_per_kwh": 7}]}, "invalid_tariff"),
    ({**TEST_TARIFF, "valid_from": "2020-02-30"}, "invalid_tariff"),
])
def test_invalid_tariffs_are_rejected(client, setup, tariff, code):
    s = setup("on_grid")
    bal = _balance(client, s)
    result = _econ(client, s["pid"], savings_basis="tariff", balance_run_id=bal["run_id"], tariff=tariff)
    assert code in {e["code"] for e in result["errors"]}


def test_tariff_out_of_force_or_unconfirmed_is_flagged(client, setup):
    s = setup("on_grid")
    bal = _balance(client, s)
    expired = {**TEST_TARIFF, "valid_to": (date.today() - timedelta(days=1)).isoformat(), "validity_confirmed": False}
    result = _econ(client, s["pid"], savings_basis="tariff", balance_run_id=bal["run_id"], tariff=expired)
    assert {"tariff_not_in_force", "tariff_validity_unconfirmed"} <= {w["code"] for w in result["warnings"]}


def test_off_grid_base_case_is_not_invented(client, setup):
    s = setup("off_grid")
    bal = _balance(client, s, battery_id=_battery(client))
    result = _econ(client, s["pid"], savings_basis="tariff", balance_run_id=bal["run_id"], tariff=TEST_TARIFF)
    assert "off_grid_base_case" in {e["code"] for e in result["errors"]}


def test_balance_run_checks(client, setup):
    s = setup("on_grid")
    base = dict(project_id=s["pid"], currency="DOP", horizon_years=10, discount_rate_percent=10,
                capex_items=[{"description": "Sistema", "amount": 1}], savings_basis="tariff", tariff=TEST_TARIFF)
    client.fail("calc.economics", "invalid_params", **base)                                     # no balance
    client.fail("calc.economics", "invalid_params", **base, balance_run_id=s["pv"]["run_id"])   # not a balance
    other = setup("on_grid")
    client.fail("calc.economics", "not_found", **base, balance_run_id=_balance(client, other)["run_id"])
