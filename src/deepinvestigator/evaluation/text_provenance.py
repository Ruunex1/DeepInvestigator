"""Explicit checkout views for two historical UTF-8 Git-text contracts only.

Not a general hash normalizer. Frozen loaders remain strict: tests opt into the
committed LF representation before passing bytes through their original checks.
Raw evaluation reports, binary artifacts and source-code byte contracts are excluded.
"""

from pathlib import Path

LF_CHECKOUT_ARTIFACTS = frozenset(
    {
        "docs/branch-reports/m5-r3b5b-a-evidence-safety-design.md",
        "evals/datasets/semantic_evidence_safety_dev_v1.json",
    }
)


class HistoricalLFTextPath(Path):
    """Read-only Path view; normalize CRLF only, never whitespace or JSON content."""

    def read_bytes(self) -> bytes:
        path = self.as_posix()
        if not any(path == name or path.endswith("/" + name) for name in LF_CHECKOUT_ARTIFACTS):
            raise ValueError("Not an approved historical LF text contract")
        raw = super().read_bytes()
        raw.decode("utf-8", errors="strict")
        return raw.replace(b"\r\n", b"\n")
