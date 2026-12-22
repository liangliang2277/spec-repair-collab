"""Structured JSON schemas for inter-agent handoff contracts."""

from __future__ import annotations

from typing import Any

DIAGNOSIS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "root_causes": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Concrete root causes identified in the source code.",
        },
        "target_files": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Relative paths of files that should be modified.",
        },
        "repair_plan": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Ordered, minimal engineering steps to fix all root causes.",
        },
        "edge_cases": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Boundary conditions and invariants that must not regress.",
        },
    },
    "required": ["root_causes", "target_files", "repair_plan", "edge_cases"],
    "additionalProperties": False,
}

REVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {
            "type": "string",
            "enum": ["APPROVE", "REQUEST_CHANGES"],
            "description": "APPROVE only if all spec requirements and edge cases are satisfied.",
        },
        "blocking_issues": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Concrete defects or missing edge-case guards that block approval.",
        },
        "edge_case_checks": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Specific boundary scenarios verified against the diff.",
        },
        "summary": {
            "type": "string",
            "description": "Concise rationale for the verdict.",
        },
    },
    "required": ["verdict", "blocking_issues", "edge_case_checks", "summary"],
    "additionalProperties": False,
}
