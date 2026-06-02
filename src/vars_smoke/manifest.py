from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ManifestRecord:
    source_doc_id: str
    source_path: str
    source_hash: str
    status: str
    chunks_emitted: int
    chunk_doc_guids: list[str]
    source_text_length: int
    errors: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ManifestRecord:
        return cls(
            source_doc_id=data["source_doc_id"],
            source_path=data.get("source_path", ""),
            source_hash=data.get("source_hash", ""),
            status=data.get("status", "unknown"),
            chunks_emitted=int(data.get("chunks_emitted", 0)),
            chunk_doc_guids=data.get("chunk_doc_guids", []),
            source_text_length=int(data.get("source_text_length", 0)),
            errors=data.get("errors", []),
        )


class ChunkerManifest:
    def __init__(self, records: list[ManifestRecord]):
        self.records = records
        self._by_id = {r.source_doc_id: r for r in records}

    @classmethod
    def load(cls, path: str) -> ChunkerManifest:
        if path.startswith("s3://"):
            return cls._load_from_s3(path)
        return cls._load_from_file(Path(path))

    @classmethod
    def _load_from_file(cls, path: Path) -> ChunkerManifest:
        records: list[ManifestRecord] = []
        with open(path) as f:
            content = f.read().strip()

        if content.startswith("["):
            for item in json.loads(content):
                records.append(ManifestRecord.from_dict(item))
        else:
            for line in content.splitlines():
                line = line.strip()
                if line:
                    records.append(ManifestRecord.from_dict(json.loads(line)))

        logger.info("Loaded manifest with %d records from %s", len(records), path)
        return cls(records)

    @classmethod
    def _load_from_s3(cls, s3_path: str) -> ChunkerManifest:
        import boto3

        parts = s3_path.replace("s3://", "").split("/", 1)
        bucket, key = parts[0], parts[1]
        s3 = boto3.client("s3")
        resp = s3.get_object(Bucket=bucket, Key=key)
        content = resp["Body"].read().decode("utf-8").strip()

        records: list[ManifestRecord] = []
        if content.startswith("["):
            for item in json.loads(content):
                records.append(ManifestRecord.from_dict(item))
        else:
            for line in content.splitlines():
                line = line.strip()
                if line:
                    records.append(ManifestRecord.from_dict(json.loads(line)))

        logger.info("Loaded manifest with %d records from %s", len(records), s3_path)
        return cls(records)

    def total_expected_chunks(self) -> int:
        return sum(r.chunks_emitted for r in self.records)

    def get_source(self, doc_id: str) -> ManifestRecord | None:
        return self._by_id.get(doc_id)

    def all_source_doc_ids(self) -> set[str]:
        return set(self._by_id.keys())

    def sources_by_status(self, status: str) -> list[ManifestRecord]:
        return [r for r in self.records if r.status == status]

    def sources_with_zero_chunks(self) -> list[ManifestRecord]:
        return [r for r in self.records if r.chunks_emitted == 0 and r.status == "success"]
