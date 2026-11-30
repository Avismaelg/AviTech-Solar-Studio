"""Etapa 2 — RF-12 inverter/supply compatibility and RF-14 protection device checks. TEST DATA only."""

from __future__ import annotations

import pytest

from ases_engine.contract import validate_calc_result
from test_stage2 import TEST_INVERTER, _out
from test_stage2b import _equipment

TEST_FUSE = {  # TEST DATA — not a real product
    "device": {"value": "fuse"}, "current_type": {"value": "dc"}, "rated_voltage": {"value": 600, "unit": "V"},
    "rated_current": {"value": 15, "unit": "A"}, "breaking_capacity": {"value": 10, "unit": "kA"},
}


def _service(client, pid, service_type="split_phase", voltage=240, frequency=60):
    for key, kw in (("service.type", {"value_text": service_type}),
                    ("service.voltage.nominal", {"value": voltage, "unit": "V"}),
                    ("service.frequency", {"value": frequency, "unit": "Hz"})):
        client.ok("measurement.record", project_id=pid, parameter=key, provenance="documentary", **kw)


def _project(client, topology):
    return client.ok("project.create", name="P", client={"name": "C"}, topology=topology)["project_id"]


def _checks(result):
    return {c["test"]: c["result"] for c in result["details"]["checks"]}


# --- RF-12 -------------------------------------------------------------------------------------------

def test_compatible_inverter_is_never_stamped_as_approved(client):
    pid = _project(client, "hybrid")
    _service(client, pid)
    inv = _equipment(client, "inverter", {**TEST_INVERTER, "anti_islanding": {"value": True}}, "Inv")
    result = client.ok("calc.inverter_check", project_id=pid, inverter_id=inv)
    validate_calc_result(result)
    assert _out(result)["compatibility"] == "compatible"
    assert result["status"] == "preliminary"


@pytest.mark.parametrize(("inverter_changes", "service", "failing"), [
    ({"frequency": {"value": 50, "unit": "Hz"}}, {}, "frequency"),
    ({"phases": {"value": "three_phase"}}, {}, "phases"),
    ({"phases": {"value": "split_phase"}}, {"service_type": "single_phase", "voltage": 120}, "phases"),
    ({"type": {"value": "grid_tie"}}, {}, "type_vs_topology"),
])
def test_acceptance_incompatible_inverter_is_excluded_without_substitute(client, inverter_changes, service, failing):
    pid = _project(client, "hybrid")
    _service(client, pid, **service)
    inv = _equipment(client, "inverter", {**TEST_INVERTER, **inverter_changes}, "Inv")
    result = client.ok("calc.inverter_check", project_id=pid, inverter_id=inv)
    assert _out(result)["compatibility"] == "incompatible"
    assert _checks(result)[failing] == "fail"
    warning = next(w for w in result["warnings"] if w["code"] == "inverter_excluded")
    assert "No se propone sustituto" in warning["message"]


def test_single_phase_inverter_on_split_phase_needs_review_not_exclusion(client):
    pid = _project(client, "on_grid")
    _service(client, pid)
    inv = _equipment(client, "inverter", {**TEST_INVERTER, "phases": {"value": "single_phase"}, "type": {"value": "grid_tie"}}, "Inv")
    result = client.ok("calc.inverter_check", project_id=pid, inverter_id=inv)
    assert _checks(result)["phases"] == "review"
    assert _checks(result)["anti_islanding"] == "review"   # not declared in this test datasheet
    assert _out(result)["compatibility"] == "review_required"


def test_off_grid_inverter_cannot_feed_an_on_grid_project(client):
    pid = _project(client, "on_grid")
    _service(client, pid)
    inv = _equipment(client, "inverter", {**TEST_INVERTER, "type": {"value": "off_grid"}}, "Inv")
    assert _checks(client.ok("calc.inverter_check", project_id=pid, inverter_id=inv))["type_vs_topology"] == "fail"


def test_dc_power_against_datasheet_maximum(client):
    pid = _project(client, "hybrid")
    _service(client, pid)
    inv = _equipment(client, "inverter", {**TEST_INVERTER, "max_dc_power": {"value": 7.8, "unit": "kW"},
                                          "anti_islanding": {"value": True}}, "Inv")
    over = client.ok("calc.inverter_check", project_id=pid, inverter_id=inv, dc_power_kwp=8.5)
    assert _checks(over)["dc_power"] == "fail"
    ok = client.ok("calc.inverter_check", project_id=pid, inverter_id=inv, dc_power_kwp=7.2)
    assert _checks(ok)["dc_power"] == "pass"


def test_export_required_but_not_declared(client):
    pid = _project(client, "on_grid")
    _service(client, pid)
    inv = _equipment(client, "inverter", {**TEST_INVERTER, "export_capable": {"value": False}, "type": {"value": "grid_tie"}}, "Inv")
    assert _checks(client.ok("calc.inverter_check", project_id=pid, inverter_id=inv, export_required=True))["export"] == "fail"


def test_missing_survey_data_prevents_validation(client):
    pid = _project(client, "hybrid")
    inv = _equipment(client, "inverter", TEST_INVERTER, "Inv")
    result = client.ok("calc.inverter_check", project_id=pid, inverter_id=inv)
    assert result["status"] == "not_computable"
    assert {e["code"] for e in result["errors"]} == {"missing_survey_data"}


# --- RF-14 -------------------------------------------------------------------------------------------

def _protect(client, project, device=TEST_FUSE, **kw):
    dev = _equipment(client, "protection", device, "Protección de prueba")
    params = dict(project_id=project["project_id"], protection_id=dev, current_type="dc", max_voltage_v=491.4,
                  operating_current_a=13.3, available_fault_current_ka=5, fault_current_source="Valor de prueba (tests)")
    params.update(kw)
    return client.ok("calc.protection_check", **params)


def test_adequate_fuse_passes_but_is_not_an_approval(client, project):
    result = _protect(client, project)
    validate_calc_result(result)
    assert _out(result)["compatibility"] == "compatible"
    assert result["status"] == "preliminary"


def test_acceptance_fuse_with_insufficient_dc_voltage_is_rejected(client, project):
    result = _protect(client, project, device={**TEST_FUSE, "rated_voltage": {"value": 250, "unit": "V"}})
    assert _checks(result)["rated_voltage"] == "fail"
    assert _out(result)["compatibility"] == "incompatible"


def test_acceptance_breaking_capacity_below_fault_current_is_rejected(client, project):
    result = _protect(client, project, available_fault_current_ka=25)
    assert _checks(result)["breaking_capacity"] == "fail"


def test_ac_device_on_dc_circuit_is_rejected(client, project):
    result = _protect(client, project, device={**TEST_FUSE, "current_type": {"value": "ac"}})
    assert _checks(result)["current_type"] == "fail"


def test_rated_current_below_operating_current_is_rejected(client, project):
    assert _checks(_protect(client, project, operating_current_a=20))["rated_current"] == "fail"


@pytest.mark.parametrize("kw", [{"available_fault_current_ka": None}, {"fault_current_source": None}])
def test_acceptance_missing_critical_data_blocks_validation(client, project, kw):
    result = _protect(client, project, **kw)
    assert result["status"] == "not_computable"
    assert result["errors"][0]["code"] == "missing_fault_current"


def test_incomplete_protection_datasheet_blocks_validation(client, project):
    result = _protect(client, project, device={k: v for k, v in TEST_FUSE.items() if k != "breaking_capacity"})
    assert result["status"] == "not_computable"
