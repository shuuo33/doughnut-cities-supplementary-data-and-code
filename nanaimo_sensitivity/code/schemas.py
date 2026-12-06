from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CityBundle:
    city: str
    documents: list[dict]
    text: str


CITY_CODING_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "city",
        "rq1_framework_use",
        "rq2_governance_entry",
        "rq3_normative_orientation",
        "rq4_outward_responsibility",
        "institutional_depth",
        "rq5_governance_prototype",
        "audit_flag",
        "researcher_review_reason",
        "boundary_case",
        "boundary_case_note",
    ],
    "properties": {
        "city": {"type": "string"},
        "rq1_framework_use": {"$ref": "#/$defs/dimension_code"},
        "rq2_governance_entry": {"$ref": "#/$defs/dimension_code"},
        "rq3_normative_orientation": {"$ref": "#/$defs/dimension_code"},
        "rq4_outward_responsibility": {"$ref": "#/$defs/dimension_code"},
        "institutional_depth": {"$ref": "#/$defs/dimension_code"},
        "rq5_governance_prototype": {"$ref": "#/$defs/dimension_code"},
        "audit_flag": {
            "type": "string",
            "enum": ["confirmed", "needs researcher review", "insufficient evidence"],
        },
        "researcher_review_reason": {"type": ["string", "null"]},
        "boundary_case": {"type": "boolean"},
        "boundary_case_note": {"type": ["string", "null"]},
    },
    "$defs": {
        "dimension_code": {
            "type": "object",
            "additionalProperties": False,
            "required": ["primary", "secondary", "rationale", "confidence", "evidence"],
            "properties": {
                "primary": {"type": "string"},
                "secondary": {"type": ["string", "null"]},
                "rationale": {"type": "string"},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                "evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": [
                            "document_title",
                            "quote_or_paraphrase",
                            "evidentiary_weight",
                        ],
                        "properties": {
                            "document_title": {"type": "string"},
                            "quote_or_paraphrase": {"type": "string"},
                            "evidentiary_weight": {
                                "type": "string",
                                "enum": ["A", "B", "C", "D", "unknown"],
                            },
                        },
                    },
                },
            },
        }
    },
}
