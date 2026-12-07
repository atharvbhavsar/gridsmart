"""CLI runner to build the 2011-2026 raw Excel dataset and index archive."""

from __future__ import annotations

import json

from gridsmart.ingestion.excel_dataset import build_extended_raw_excel_dataset

if __name__ == "__main__":
    summary = build_extended_raw_excel_dataset()
    print(json.dumps(summary, indent=2))
