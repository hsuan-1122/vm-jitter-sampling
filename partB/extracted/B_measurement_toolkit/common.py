"""Shared data contract; timestamps are integer ns relative to each run's epoch."""
import csv
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

FIELDS = ['sample_index', 'target_time_ns', 'actual_time_ns', 'read_end_time_ns', 'value']

def new_run(path, **settings):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=False)
    meta = dict(schema_version=1, created_utc=datetime.now(timezone.utc).isoformat(),
                platform=platform.platform(), python=sys.version, status='incomplete', **settings)
    save_json(path / 'metadata.json', meta)
    return path, meta

def save_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')

def write_samples(path, rows):
    with Path(path).open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        writer.writerows(rows)
