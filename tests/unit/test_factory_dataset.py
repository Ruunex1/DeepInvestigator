import json

import pytest

from deepinvestigator.datasets.factory import generate, validate


@pytest.fixture(autouse=True)
def offline_manuals(tmp_path, monkeypatch):
    corpus = tmp_path / "data/corpus"
    corpus.mkdir(parents=True)
    for letter in "ABC":
        (corpus / f"manual_{letter}_rev2.pdf").write_bytes(f"simulated {letter}".encode())
    monkeypatch.chdir(tmp_path)


def test_deterministic_and_overwrite(tmp_path):
    left, right = tmp_path / "left", tmp_path / "right"
    assert generate(left, readings_per_machine=60) == generate(right, readings_per_machine=60)
    assert {p.name: p.read_bytes() for p in left.iterdir()} == {
        p.name: p.read_bytes() for p in right.iterdir()
    }
    with pytest.raises(FileExistsError):
        generate(left, readings_per_machine=60)


def test_variation_and_tamper(tmp_path):
    left, right = tmp_path / "left", tmp_path / "right"
    generate(left, readings_per_machine=60)
    generate(right, seed=7, readings_per_machine=60)
    assert (left / "sensor_readings.csv").read_bytes() != (
        right / "sensor_readings.csv"
    ).read_bytes()
    path = left / "sensor_readings.csv"
    path.write_bytes(path.read_bytes().replace(b"forming_temperature", b"invented_temperature", 1))
    with pytest.raises(ValueError, match="hash mismatch"):
        validate(left)


def test_rehashed_foreign_key_rejected(tmp_path):
    import hashlib

    output = tmp_path / "dataset"
    generate(output, readings_per_machine=60)
    path = output / "machines.csv"
    path.write_bytes(path.read_bytes().replace(b"L-A", b"L-X", 1))
    manifest_path = output / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["tables"]["machines"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="machine reference"):
        validate(output)


@pytest.mark.parametrize(
    ("table", "old", "new", "message"),
    [
        ("sensor_readings", "degC", "watts", "signal, unit or range"),
        ("sensor_readings", "2026-02-01T00:01:00Z", "2026-01-31T23:59:00Z", "ordered"),
        ("batches", "B-A-000,M-A-01", "B-A-000,M-X-01", "machine reference"),
        ("batches", "200,0", "0,0", "invalid batch interval or counts"),
    ],
)
def test_rehashed_semantic_invalidity(tmp_path, table, old, new, message):
    import hashlib

    output = tmp_path / "dataset"
    generate(output, readings_per_machine=60)
    path = output / f"{table}.csv"
    path.write_bytes(path.read_bytes().replace(old.encode(), new.encode(), 1))
    manifest_path = output / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["tables"][table]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match=message):
        validate(output)


def test_rehashed_document_path_traversal_rejected(tmp_path):
    import hashlib

    output = tmp_path / "dataset"
    generate(output, readings_per_machine=60)
    path = output / "documents.csv"
    path.write_bytes(
        path.read_bytes().replace(
            b"data/corpus/manual_A_rev2.pdf", b"data/corpus/manual_x/../../private.txt", 1
        )
    )
    manifest_path = output / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["tables"]["documents"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="invalid document path"):
        validate(output)
