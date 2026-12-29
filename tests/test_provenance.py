"""Synthetic tests for SHA-256 provenance verification."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from test_training import CHANNELS, START, TRANSFERRED, write_dataset

from esa_audit import provenance, training


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_small(data: Path, out: Path) -> None:
    edges = [START + pd.DateOffset(months=n) for n in (1, 2, 3)]
    training.main(
        [
            "--mission",
            "mission1",
            "--data",
            str(data),
            "--out",
            str(out),
            "--repeats",
            "5",
            "--history-start",
            str(START),
            "--boundaries",
            *(str(date.date()) for date in edges),
            "--configs",
            TRANSFERRED[0],
        ]
    )


@pytest.fixture(scope="module")
def sample_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("provenance_run")
    data = write_dataset(root / "mission1")
    for parquet in sorted((data / "smed").glob("*.parquet")):
        parquet.with_suffix(".json").write_text('{"mission": "mission1"}\n', encoding="utf-8")
    out = root / "out"
    _run_small(data, out)
    return data, out


def _clone_run(sample_run: tuple[Path, Path], tmp_path: Path) -> tuple[Path, Path]:
    src_data, src_out = sample_run
    data = tmp_path / "mission1"
    out = tmp_path / "out"
    shutil.copytree(src_data, data)
    shutil.copytree(src_out, out)
    return data, out


def test_verify_clean_run_passes(sample_run: tuple[Path, Path], capsys) -> None:
    data, out = sample_run
    rc = provenance.main(["--run", str(out), "--data", str(data)])
    stdout = capsys.readouterr().out
    assert rc == 0
    assert "MATCH" in stdout
    assert "0 changed, 0 missing, 0 unrecorded" in stdout


def test_verify_legacy_smed_without_json_reports_unrecorded(tmp_path: Path, capsys) -> None:
    data = write_dataset(tmp_path / "mission1")
    out = tmp_path / "out"
    _run_small(data, out)

    rc = provenance.main(["--run", str(out), "--data", str(data)])
    stdout = capsys.readouterr().out
    assert rc == 0
    assert "UNRECORDED" in stdout
    assert "origin not recorded" in stdout
    assert "0 changed, 0 missing, 2 unrecorded" in stdout


def test_verify_legacy_run_json_without_new_sections(tmp_path: Path, capsys) -> None:
    data = write_dataset(tmp_path / "mission1")
    parquets = sorted((data / "smed").glob("*.parquet"))
    out = tmp_path / "legacy_run"
    out.mkdir()
    legacy = {
        "parameters": {"mission": "mission1", "channels": CHANNELS},
        "smed_sha256": {p.name: _sha256(p) for p in parquets},
    }
    (out / "run.json").write_text(json.dumps(legacy, indent=2), encoding="utf-8")

    assert provenance.main(["--run", str(out), "--data", str(data)]) == 0
    stdout = capsys.readouterr().out
    assert "MATCH" in stdout
    assert "UNRECORDED" in stdout

    with parquets[0].open("ab") as fh:
        fh.write(b"x")
    assert provenance.main(["--run", str(out), "--data", str(data)]) == 1
    assert "CHANGED" in capsys.readouterr().out


def test_verify_fails_when_nothing_could_be_checked(tmp_path: Path, capsys) -> None:
    (tmp_path / "run.json").write_text("{}", encoding="utf-8")
    assert provenance.main(["--run", str(tmp_path), "--data", str(tmp_path)]) == 1
    assert "Nothing could be checked" in capsys.readouterr().err


def test_training_rejects_a_smed_note_written_for_other_alarms(tmp_path: Path) -> None:
    data = write_dataset(tmp_path / "mission1")
    alarms = min((data / "smed").glob("*.parquet"))
    note = {"mission": "mission1", "output_sha256": {alarms.name: "0" * 64}}
    alarms.with_suffix(".json").write_text(json.dumps(note), encoding="utf-8")
    with pytest.raises(ValueError, match="does not describe"):
        _run_small(data, tmp_path / "out")


@pytest.mark.parametrize(
    ("target", "expected_name"),
    [
        ("data/labels.csv", "labels.csv"),
        ("data/channels/channel_1.parquet", "channel_1.parquet"),
        ("data/smed/first.parquet", "2006-11-01_2006-12-01.parquet"),
        ("data/smed/first.json", "2006-11-01_2006-12-01.json"),
        ("out/summary.csv", "summary.csv"),
    ],
)
def test_verify_detects_changed_file(
    sample_run: tuple[Path, Path], tmp_path: Path, capsys, target: str, expected_name: str
) -> None:
    data, out = _clone_run(sample_run, tmp_path)
    if target == "data/smed/first.parquet":
        path = min((data / "smed").glob("*.parquet"))
    elif target == "data/smed/first.json":
        path = min((data / "smed").glob("*.json"))
    elif target.startswith("data/"):
        path = data / target.removeprefix("data/")
    else:
        path = out / target.removeprefix("out/")

    with path.open("ab") as fh:
        fh.write(b"\n")

    rc = provenance.main(["--run", str(out), "--data", str(data)])
    stdout = capsys.readouterr().out
    assert rc == 1
    assert "CHANGED" in stdout
    assert expected_name in stdout


@pytest.mark.parametrize(
    "victim", ["data/labels.csv", "data/channels/channel_2.parquet", "out/summary.csv"]
)
def test_verify_detects_missing_file(
    sample_run: tuple[Path, Path], tmp_path: Path, capsys, victim: str
) -> None:
    data, out = _clone_run(sample_run, tmp_path)
    path = (
        data / victim.removeprefix("data/")
        if victim.startswith("data/")
        else out / victim.removeprefix("out/")
    )
    path.unlink()

    rc = provenance.main(["--run", str(out), "--data", str(data)])
    stdout = capsys.readouterr().out
    assert rc == 1
    assert "MISSING" in stdout
    assert path.name in stdout


def test_verify_rejects_unsafe_filename_and_missing_run_json(
    sample_run: tuple[Path, Path], tmp_path: Path, capsys
) -> None:
    data, out = _clone_run(sample_run, tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_text("secret", encoding="utf-8")

    run_json = out / "run.json"
    meta = json.loads(run_json.read_text(encoding="utf-8"))
    meta["labels_sha256"]["../secret.txt"] = _sha256(secret)
    run_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    assert provenance.main(["--run", str(out), "--data", str(data)]) == 1
    stdout = capsys.readouterr().out
    assert "CHANGED" in stdout
    assert "unsafe" in stdout

    run_json.unlink()
    assert provenance.main(["--run", str(out), "--data", str(data)]) == 1
    assert capsys.readouterr().err


def test_python_m_esa_audit_provenance_cli(sample_run: tuple[Path, Path]) -> None:
    data, out = sample_run
    proc = subprocess.run(
        [sys.executable, "-m", "esa_audit.provenance", "--run", str(out), "--data", str(data)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "0 changed, 0 missing, 0 unrecorded" in proc.stdout


def test_the_filter_leaves_the_test_period_out(tmp_path: Path) -> None:
    path, boundary = tmp_path / "channel.parquet", pd.Timestamp("2007-01-01")
    times = [boundary - pd.Timedelta("1s"), boundary]
    pd.DataFrame({"timestamp": times, "value": [1.0, 2.0]}).to_parquet(path)
    table, digest = provenance.read_parquet_hashed(path, filters=[("timestamp", "<", boundary)])
    assert table.value.tolist() == [1.0]
    assert digest == _sha256(path)  # The hash is that of the whole file.
