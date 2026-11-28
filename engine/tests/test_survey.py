"""RF-02 — Adaptive technical survey."""

from __future__ import annotations

import pytest

from ases_engine import survey


def _ans(client, pid, key, text=None, value=None, unit=None, provenance="documentary", **kw):
    params = dict(project_id=pid, parameter=key, provenance=provenance, **kw)
    if text is not None:
        params["value_text"] = text
    if value is not None:
        params.update(value=value, unit=unit)
    return client.ok("measurement.record", **params)


def _req(client, pid) -> dict:
    data = client.ok("survey.requirements", project_id=pid)
    data["by_key"] = {f["key"]: f for f in data["fields"]}
    return data


def _project(client, topology):
    return client.ok("project.create", name="P", client={"name": "C"}, topology=topology,
                     location={"municipality": "Santo Domingo Este"})["project_id"]


def test_acceptance_hybrid_with_generator_requires_transfer_and_critical_loads(client):
    pid = _project(client, "hybrid")
    _ans(client, pid, "generator.present", "yes")
    by_key = _req(client, pid)["by_key"]
    assert by_key["generator.transfer_type"]["required"] is True
    assert by_key["loads.critical"]["required"] is True
    assert by_key["loads.critical"]["status"] == "missing"
    assert "loads.critical" in _req(client, pid)["missing_required"]

    client.ok("load.add", project_id=pid, name="Nevera", power_w=150, quantity=1, hours_per_day=24,
              criticality="critical", provenance="documentary")
    _ans(client, pid, "generator.transfer_type", "manual")
    data = _req(client, pid)
    assert data["by_key"]["loads.critical"]["status"] == "recorded"
    assert "generator.transfer_type" not in data["missing_required"]


def test_acceptance_on_grid_without_backup_does_not_require_battery(client):
    pid = _project(client, "on_grid")
    _ans(client, pid, "backup.required", "no")
    _ans(client, pid, "generator.present", "no")
    by_key = _req(client, pid)["by_key"]
    assert by_key["existing.battery.present"]["required"] is False
    assert by_key["existing.battery.capacity"]["required"] is None or by_key["existing.battery.capacity"]["required"] is False
    assert by_key["loads.critical"]["required"] is False
    assert by_key["generator.transfer_type"]["required"] is False


def test_on_grid_with_backup_does_require_battery_question(client):
    pid = _project(client, "on_grid")
    _ans(client, pid, "backup.required", "yes")
    by_key = _req(client, pid)["by_key"]
    assert by_key["existing.battery.present"]["required"] is True
    assert by_key["loads.critical"]["required"] is True


def test_dependent_fields_are_indeterminate_until_answered(client):
    pid = _project(client, None)
    data = _req(client, pid)
    transfer = data["by_key"]["generator.transfer_type"]
    assert transfer["required"] is None
    assert transfer["depends_on"] == ["generator.present", "project.topology"]
    assert data["complete"] is False
    assert "project.topology" in data["missing_required"]


def test_false_branch_resolves_without_waiting_for_other_answers(client):
    pid = _project(client, None)
    _ans(client, pid, "generator.present", "no")
    # all(...) with one False is False even though topology is still missing.
    assert _req(client, pid)["by_key"]["generator.transfer_type"]["required"] is False


def test_phase_voltages_adapt_to_service_type(client):
    pid = _project(client, "on_grid")
    _ans(client, pid, "service.type", "single_phase")
    by_key = _req(client, pid)["by_key"]
    assert by_key["service.voltage.l2_n"]["required"] is False
    assert by_key["service.voltage.l3_n"]["required"] is False
    pid3 = _project(client, "on_grid")
    _ans(client, pid3, "service.type", "three_phase")
    by_key = _req(client, pid3)["by_key"]
    assert by_key["service.voltage.l2_n"]["required"] is True
    assert by_key["service.voltage.l3_n"]["required"] is True


def test_unknown_with_reason_counts_as_answered_but_is_reported(client):
    pid = _project(client, "on_grid")
    client.ok("measurement.record", project_id=pid, parameter="service.conductor", provenance="unknown",
              unknown_reason="acometida subterránea no visible")
    response = client.call("survey.requirements", project_id=pid)
    data = response["data"]
    field = next(f for f in data["fields"] if f["key"] == "service.conductor")
    assert field["status"] == "unknown"
    assert field["unknown_reasons"] == ["acometida subterránea no visible"]
    assert "service.conductor" not in data["missing_required"]
    assert "service.conductor" in data["unknown_required"]
    assert any(w["code"] == "required_value_unknown" for w in response["warnings"])


def test_contradictory_answers_are_conflicting_and_block_completion(client):
    pid = _project(client, "hybrid")
    _ans(client, pid, "generator.present", "yes")
    _ans(client, pid, "generator.present", "no")
    data = _req(client, pid)
    assert data["by_key"]["generator.present"]["status"] == "conflicting"
    assert data["by_key"]["generator.transfer_type"]["required"] is None
    assert "generator.present" in data["conflicting"] and data["complete"] is False


def test_complete_survey_on_grid(client):
    pid = _project(client, "on_grid")
    for key, text in [("site.property_type", "residential"), ("site.access", "escalera al techo"),
                      ("service.type", "split_phase"), ("service.conductor", "2 AWG Al triplex"),
                      ("grounding.inspection", "varilla visible"), ("protections.existing", "breakers en tablero"),
                      ("backup.required", "no"), ("generator.present", "no"), ("existing.inverter.present", "no")]:
        _ans(client, pid, key, text)
    for key, value, unit in [("distance.array_to_inverter", 12, "m"), ("distance.inverter_to_main_panel", 3, "m"),
                             ("service.voltage.nominal", 240, "V"), ("service.frequency", 60, "Hz"),
                             ("service.voltage.l1_n", 121, "V"), ("service.voltage.l2_n", 119, "V"),
                             ("main_breaker.rating", 100, "A")]:
        _ans(client, pid, key, value=value, unit=unit)
    data = _req(client, pid)
    assert data["missing_required"] == [] and data["indeterminate"] == [] and data["conflicting"] == []
    assert data["complete"] is True


@pytest.mark.parametrize(
    ("key", "kw"),
    [
        ("service.type", {"value_text": "monofásica"}),                  # not in options
        ("generator.present", {"value_text": "sí"}),                     # boolean is yes/no
        ("service.frequency", {"value": 60.0, "unit": "V"}),             # wrong dimension
        ("distance.array_to_inverter", {"value_text": "doce metros"}),   # quantity needs a number
        ("site.access", {"value": 1.0, "unit": "m"}),                    # text field
    ],
)
def test_catalog_values_are_validated_on_entry(client, project, key, kw):
    client.fail("measurement.record", "invalid_measurement", project_id=project["project_id"], parameter=key,
                provenance="documentary", **kw)


def test_units_are_accepted_in_any_compatible_unit(client, project):
    _ans(client, project["project_id"], "distance.array_to_inverter", value=1200, unit="cm")
    _ans(client, project["project_id"], "existing.battery.capacity", value=5000, unit="Wh")


def test_virtual_fields_cannot_be_recorded_as_measurements(client, project):
    client.fail("measurement.record", "invalid_measurement", project_id=project["project_id"],
                parameter="loads.critical", value_text="nevera", provenance="documentary")


def test_catalog_is_consistent_and_draft():
    doc = survey.catalog()
    assert doc["status"] == "draft"
    assert "[PENDIENTE]" in doc["review"]
    from ases_engine.diagnosis import DIAGNOSTIC_PARAMETERS
    assert DIAGNOSTIC_PARAMETERS <= set(survey.fields_by_key())


def test_catalog_command_returns_catalog(client):
    assert client.ok("survey.catalog")["catalog_id"] == "survey_catalog"


@pytest.mark.parametrize(
    ("cond", "values", "expected"),
    [
        ({"always": True}, {}, True),
        ({"field": "a", "equals": "x"}, {}, None),
        ({"field": "a", "in": ["x", "y"]}, {"a": "y"}, True),
        ({"all": [{"field": "a", "equals": "x"}, {"field": "b", "equals": "x"}]}, {"a": "z"}, False),
        ({"all": [{"field": "a", "equals": "x"}, {"field": "b", "equals": "x"}]}, {"a": "x"}, None),
        ({"any": [{"field": "a", "equals": "x"}, {"field": "b", "equals": "x"}]}, {"b": "x"}, True),
        ({"any": [{"field": "a", "equals": "x"}, {"field": "b", "equals": "x"}]}, {"a": "z"}, None),
        ({"any": [{"field": "a", "equals": "x"}, {"field": "b", "equals": "x"}]}, {"a": "z", "b": "z"}, False),
    ],
)
def test_three_valued_logic(cond, values, expected):
    assert survey.evaluate(cond, values)[0] is expected


def test_latest_reading_wins_even_within_the_same_millisecond(client, project):
    """Regression: ties on created_at were broken by random UUIDs, so 'latest' was not deterministic."""
    pid = project["project_id"]
    for value in range(100, 130):
        _ans(client, pid, "service.voltage.nominal", value=float(value), unit="V")
    field = _req(client, pid)["by_key"]["service.voltage.nominal"]
    assert field["value"] == 129.0
