from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPORTS_DIR = Path(__file__).resolve().parent.parent.parent / "reports"


def save_json_report(index_name: str, results: dict[str, Any]) -> Path:
    REPORTS_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    path = REPORTS_DIR / f"{index_name}_{timestamp}.json"

    report = {
        "index": index_name,
        "timestamp": timestamp,
        "summary": {
            "total": results.get("total", 0),
            "passed": results.get("passed", 0),
            "failed": results.get("failed", 0),
            "skipped": results.get("skipped", 0),
        },
        "tests": results.get("tests", []),
    }

    with open(path, "w") as f:
        json.dump(report, f, indent=2, default=str)

    return path
