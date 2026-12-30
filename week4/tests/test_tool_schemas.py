"""Every tool has a clear name, a long enough description and a fully described schema that Gemini accepts."""

import json
import re

import pytest

from clinic_agent.tools import CLINIC_TOOLS, TOOLS

NAMES = [t["name"] for t in TOOLS]
# What Gemini's functionDeclarations accept in a parameter schema (a subset of OpenAPI).
ALLOWED_KEYS = {"type", "description", "enum", "properties", "required", "items", "format", "nullable", "minimum", "maximum"}


def test_ten_clinic_tools_with_unique_names():
    assert len(TOOLS) == 10   # save_report gave way to the patch register
    assert len(set(NAMES)) == len(NAMES)


@pytest.mark.parametrize("t", TOOLS, ids=NAMES)
def test_name_and_description(t):
    assert re.fullmatch(r"[a-z][a-z0-9_]{2,40}", t["name"])
    assert len(t["description"]) > 40
    assert set(t) == {"name", "description", "parameters"}


@pytest.mark.parametrize("t", TOOLS, ids=NAMES)
def test_schema_is_described_and_consistent(t):
    p = t["parameters"]
    assert p["type"] == "object"
    assert p["properties"], "Gemini rejects an object schema with no properties"
    for name, prop in p["properties"].items():
        assert prop.get("description"), f"{t['name']}.{name} has no description"
        assert prop["type"] in {"string", "boolean", "integer", "number", "array", "object"}
        assert set(prop) <= ALLOWED_KEYS, f"{t['name']}.{name}: {set(prop) - ALLOWED_KEYS}"
        if "enum" in prop:
            assert prop["enum"] and prop["type"] == "string"
    for r in p.get("required", []):
        assert r in p["properties"], f"{t['name']}: required {r} is not a property"


def test_declarations_serialise_as_gemini_function_declarations():
    body = json.loads(json.dumps({"tools": [{"functionDeclarations": TOOLS}]}))
    assert [d["name"] for d in body["tools"][0]["functionDeclarations"]] == NAMES


def test_the_clinic_tools_are_known():
    assert CLINIC_TOOLS == {"get_readiness_gaps", "list_open_deadlines", "get_security_checklist", "get_vendor_status",
                            "get_notice_status", "get_training_status", "get_device_inventory"}
