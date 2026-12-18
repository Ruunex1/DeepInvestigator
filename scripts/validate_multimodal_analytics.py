"""Explicit local-only validation; does not generate data or run inference."""

import argparse
import json
from pathlib import Path

from deepinvestigator.datasets.analytics import FactoryAnalytics
from deepinvestigator.services.evidence import collect_analytics_evidence
from deepinvestigator.tools.structured_analytics import CalculateStatisticsTool, QueryDatasetTool


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    arguments = parser.parse_args()
    backend = FactoryAnalytics(arguments.dataset)
    try:
        counts = {}
        for name, tool, query in (
            ("records", QueryDatasetTool(backend), {"table": "machines"}),
            ("sample_rate", CalculateStatisticsTool(backend), {"metric": "defect_rate"}),
            (
                "grouped_count",
                CalculateStatisticsTool(backend),
                {"metric": "count", "group_by": "machine_id"},
            ),
        ):
            counts[name] = len(collect_analytics_evidence([], tool, query))
        print(
            json.dumps(
                {
                    "dataset_version": backend.dataset_version,
                    "manifest_sha256": backend.manifest_sha256,
                    "evidence_counts": counts,
                }
            )
        )
    finally:
        backend.close()


if __name__ == "__main__":
    main()
