"""Parse pytest JUnit XML and coverage JSON into domain objects."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET

from app.schemas.workflow import TestCaseResult

_MAX_DETAIL = 4000


def parse_junit(xml_text: str | None) -> list[TestCaseResult]:
    if not xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    cases: list[TestCaseResult] = []
    for case in root.iter("testcase"):
        status = "passed"
        message = details = None
        for tag in ("failure", "error", "skipped"):
            node = case.find(tag)
            if node is not None:
                status = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                message = node.get("message")
                details = (node.text or "")[:_MAX_DETAIL] or None
                break
        try:
            duration = float(case.get("time", "0")) * 1000
        except ValueError:
            duration = 0.0
        cases.append(
            TestCaseResult(
                name=case.get("name", "?"),
                classname=case.get("classname", ""),
                status=status,
                duration_ms=round(duration, 2),
                message=(message or "")[:500] or None,
                details=details,
            )
        )
    return cases


def parse_coverage(json_text: str | None) -> float | None:
    if not json_text:
        return None
    try:
        data = json.loads(json_text)
        return round(float(data["totals"]["percent_covered"]), 1)
    except (ValueError, KeyError, TypeError):
        return None
