"""
Unit tests for Jinja2 TemplateEngine and unified diff generation.
"""

import pytest
from app.services.template_engine import DEFAULT_TEMPLATES, TemplateEngine


def test_render_vlan_template_success():
    engine = TemplateEngine()
    template_content = DEFAULT_TEMPLATES["cisco_ios_vlan"]["content"]

    variables = {
        "vlan_id": 100,
        "vlan_name": "CORP_DATA",
        "ip_address": "10.100.1.1",
        "subnet_mask": "255.255.255.0",
    }

    rendered = engine.render(template_content, variables)
    assert "vlan 100" in rendered
    assert "name CORP_DATA" in rendered
    assert "interface Vlan100" in rendered
    assert "ip address 10.100.1.1 255.255.255.0" in rendered


def test_render_missing_required_variable_raises_error():
    engine = TemplateEngine()
    template_content = "vlan {{ vlan_id }}\n name {{ vlan_name }}"

    with pytest.raises(ValueError, match="Missing required template variable"):
        engine.render(template_content, {"vlan_id": 200})  # Missing vlan_name


def test_variable_schema_validation():
    engine = TemplateEngine()
    schema = {
        "vlan_id": {"type": "integer", "required": True},
        "vlan_name": {"type": "string", "required": True},
        "description": {"type": "string", "required": False},
    }

    # Case 1: Missing required vlan_name
    errors = engine.validate_variables({"vlan_id": 10}, schema)
    assert len(errors) == 1
    assert "vlan_name" in errors[0]

    # Case 2: All required present
    valid_errors = engine.validate_variables({"vlan_id": 10, "vlan_name": "GUEST"}, schema)
    assert len(valid_errors) == 0


def test_unified_diff_generation():
    engine = TemplateEngine()
    baseline = "interface GigabitEthernet0/1\n description Old Uplink\n switchport mode access\n"
    candidate = "interface GigabitEthernet0/1\n description New 10G Uplink\n switchport mode trunk\n"

    diff = engine.generate_diff(baseline, candidate)
    assert "--- running-config" in diff
    assert "+++ candidate-config" in diff
    assert "- description Old Uplink" in diff
    assert "+ description New 10G Uplink" in diff
