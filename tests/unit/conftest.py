"""Self-contained temporary native analytics data; never rewrites operational datasets."""

import pytest

from deepinvestigator.datasets.factory import generate


@pytest.fixture
def factory_dataset(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    corpus = tmp_path / "data/corpus"
    corpus.mkdir(parents=True)
    for letter in "ABC":
        (corpus / f"manual_{letter}_rev2.pdf").write_bytes(f"fixture manual {letter}".encode())
    dataset = tmp_path / "factory"
    generate(dataset, readings_per_machine=120)
    return dataset
