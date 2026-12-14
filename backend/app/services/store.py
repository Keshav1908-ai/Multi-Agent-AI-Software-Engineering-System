"""JSON file persistence for workflow records (one file per workflow)."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from app.core.errors import NotFoundError

logger = logging.getLogger(__name__)

WORKFLOW_ID_RE = re.compile(r"^wf_[0-9a-f]{12}$")


def validate_workflow_id(workflow_id: str) -> str:
    if not WORKFLOW_ID_RE.match(workflow_id or ""):
        raise NotFoundError(f"Workflow {workflow_id!r} not found.")
    return workflow_id


class WorkflowStore:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, workflow_id: str) -> Path:
        # The id is validated against a strict pattern, so it cannot traverse paths.
        return self.directory / f"{validate_workflow_id(workflow_id)}.json"

    def save(self, workflow_id: str, data: dict) -> None:
        path = self._path(workflow_id)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, default=str), encoding="utf-8")
        os.replace(tmp, path)

    def load_all(self) -> list[dict]:
        records = []
        for path in sorted(self.directory.glob("wf_*.json")):
            try:
                records.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                logger.exception("could not load workflow file", extra={"file": path.name})
        return records

    def delete(self, workflow_id: str) -> None:
        self._path(workflow_id).unlink(missing_ok=True)
