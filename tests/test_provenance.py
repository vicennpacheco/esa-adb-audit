"""Synthetic tests for SHA-256 provenance helpers and the verification CLI."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from test_training import CHANNELS, FIRST, SECOND, START, TRANSFERRED, write_dataset

from esa_audit import provenance, training


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_smed_sidecar(
    data: Path,
    parquet_path: Path,
    *,
    labels_sha256: dict[str, str] | None = None,
    channels_sha256: dict[str, str] | None = None,
) -> Path:
    meta = {
        "commit": "a" * 40,
        "uncommitted_changes": False,
        "mission": "mission1",
        "dates": {
            "warmup_start": START.isoformat(),
            "score_start": FIRST.isoformat(),
            "score_end": SECOND.isoformat(),
        },
        "channels": CHANNELS,
        "parameters": {"max_gap": "0 days 01:00:00"},
        "versions": {"python": "3.12"},
        "labels_sha256": labels_sha256 or {"labels.csv": _sha256(data / "labels.csv")},
        "channels_sha256": channels_sha256
        or {f"{name}.parquet": _sha256(data / "channels" / f"{name}.parquet") for name in CHANNELS},
        "output_sha256": {parquet_path.name: _sha256(parquet_path)},
    }
    sidecar = parquet_path.with_suffix(".json")
    sidecar.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return sidecar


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
        _write_smed_sidecar(data, parquet)
    out = root / "out"
    _run_small(data, out)
    return data, out


def _clone_run(sample_run: tuple[Path, Path], tmp_path: Path) -> tuple[Path, Path]:
    src_data, src_out = sample_run
    data = tmp_path / "mission1"
    out = tmp_path / "out"
    shutil.copytree(src_data, data)
    shutil.copytree(src_out, out)
    run_json = out / "run.json"
    meta = json.loads(run_json.read_text(encoding="utf-8"))
    meta["data_dir"] = data.as_posix()
    run_json.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return data, out


def test_chunked_hashing_and_stream_readers(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(provenance, "CHUNK_SIZE", 64)

    csv_path = tmp_path / "labels.csv"
    csv_path.write_text(
        "ID,Channel,StartTime,EndTime\n" + "e1,channel_1,2006-01-01,2006-01-02\n" * 20,
        encoding="utf-8",
    )
    table, digest = provenance.read_csv_hashed(csv_path)
    assert len(table) == 20
    assert digest == _sha256(csv_path) == provenance.sha256_file(csv_path)

    pq_path = tmp_path / "ch.parquet"
    df = pd.DataFrame(
        {"timestamp": pd.date_range("2006-01-01", periods=5, freq="1h"), "value": range(5)}
    )
    df.to_parquet(pq_path, index=False)
    loaded, pq_digest = provenance.read_parquet_hashed(
        pq_path, filters=[("timestamp", "<", pd.Timestamp("2006-01-01 03:00"))]
    )
    assert len(loaded) == 3
    assert pq_digest == _sha256(pq_path)

    json_target = tmp_path / "meta.json"
    provenance.atomic_write_json(json_target, {"ok": True})
    assert json.loads(json_target.read_text(encoding="utf-8")) == {"ok": True}
    assert not list(tmp_path.glob("*.tmp"))

    def explode(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(provenance.os, "replace", explode)
    with pytest.raises(OSError, match="disk full"):
        provenance.atomic_write_json(json_target, {"ok": False})
    assert json.loads(json_target.read_text(encoding="utf-8")) == {"ok": True}
    assert not list(tmp_path.glob("*.tmp"))


def test_verify_clean_run_with_smed_provenance_passes(
    sample_run: tuple[Path, Path], capsys
) -> None:
    _, out = sample_run
    rc = provenance.main(["--run", str(out)])
    stdout = capsys.readouterr().out
    assert rc == 0
    assert "MATCH" in stdout
    assert "CHANGED" not in stdout
    assert "MISSING" not in stdout
    assert "UNRECORDED" not in stdout
    assert "0 changed, 0 missing, 0 unrecorded" in stdout


def test_verify_legacy_smed_without_json_reports_unrecorded_and_exits_zero(
    tmp_path: Path, capsys
) -> None:
    data = write_dataset(tmp_path / "mission1")
    out = tmp_path / "out"
    _run_small(data, out)

    rc = provenance.main(["--run", str(out)])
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
        "commit": "a" * 40,
        "parameters": {"mission": "mission1", "channels": CHANNELS},
        "smed_sha256": {p.name: _sha256(p) for p in parquets},
    }
    (out / "run.json").write_text(json.dumps(legacy, indent=2), encoding="utf-8")

    rc = provenance.main(["--run", str(out), "--data", str(data)])
    stdout = capsys.readouterr().out
    assert rc == 0
    assert "MATCH" in stdout
    assert "UNRECORDED" in stdout

    # Tampering with a SMED parquet in a legacy run is still caught.
    with parquets[0].open("ab") as fh:
        fh.write(b"x")
    rc2 = provenance.main(["--run", str(out), "--data", str(data)])
    stdout2 = capsys.readouterr().out
    assert rc2 == 1
    assert "CHANGED" in stdout2
    assert parquets[0].name in stdout2


@pytest.mark.parametrize(
    ("target", "expected_name"),
    [
        ("data/labels.csv", "labels.csv"),
        ("data/anomaly_types.csv", "anomaly_types.csv"),
        ("data/channels.csv", "channels.csv"),
        ("data/channels/channel_1.parquet", "channel_1.parquet"),
        ("data/smed/first.parquet", "2006-11-01_2006-12-01.parquet"),
        ("data/smed/first.json", "2006-11-01_2006-12-01.json"),
        ("out/summary.csv", "summary.csv"),
    ],
)
def test_verify_detects_changed_files_and_exits_nonzero(
    sample_run: tuple[Path, Path],
    tmp_path: Path,
    capsys,
    target: str,
    expected_name: str,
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

    rc = provenance.main(["--run", str(out)])
    stdout = capsys.readouterr().out
    assert rc != 0
    assert "CHANGED" in stdout
    assert expected_name in stdout


def test_verify_detects_smed_json_disagreement_with_current_inputs(tmp_path: Path, capsys) -> None:
    """Catch when SMED was run on older channel bytes than training.py later used."""
    data = write_dataset(tmp_path / "mission1")
    parquets = sorted((data / "smed").glob("*.parquet"))
    stale_channels = {
        "channel_1.parquet": "0" * 64,
        "channel_2.parquet": _sha256(data / "channels" / "channel_2.parquet"),
    }
    _write_smed_sidecar(data, parquets[0], channels_sha256=stale_channels)
    _write_smed_sidecar(data, parquets[1])
    out = tmp_path / "out"
    _run_small(data, out)

    rc = provenance.main(["--run", str(out)])
    stdout = capsys.readouterr().out
    assert rc == 1
    assert "CHANGED" in stdout
    assert "channel_1.parquet" in stdout


@pytest.mark.parametrize(
    "victim", ["data/labels.csv", "data/channels/channel_2.parquet", "out/summary.csv"]
)
def test_verify_detects_missing_recorded_file(
    sample_run: tuple[Path, Path], tmp_path: Path, capsys, victim: str
) -> None:
    data, out = _clone_run(sample_run, tmp_path)
    path = (
        data / victim.removeprefix("data/")
        if victim.startswith("data/")
        else out / victim.removeprefix("out/")
    )
    path.unlink()

    rc = provenance.main(["--run", str(out)])
    stdout = capsys.readouterr().out
    assert rc == 2
    assert "MISSING" in stdout
    assert path.name in stdout


def test_verify_data_override_option(sample_run: tuple[Path, Path], tmp_path: Path, capsys) -> None:
    data, out = _clone_run(sample_run, tmp_path)
    moved = tmp_path / "moved_mission1"
    shutil.move(data, moved)

    rc = provenance.main(["--run", str(out), "--data", str(moved)])
    stdout = capsys.readouterr().out
    assert rc == 0
    assert "0 changed, 0 missing, 0 unrecorded" in stdout


def test_verify_rejects_path_traversal_and_invalid_run_json(
    sample_run: tuple[Path, Path], tmp_path: Path, capsys
) -> None:
    _, out = _clone_run(sample_run, tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_text("secret", encoding="utf-8")

    run_json = out / "run.json"
    meta = json.loads(run_json.read_text(encoding="utf-8"))
    meta["labels_sha256"]["../secret.txt"] = _sha256(secret)
    run_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    rc = provenance.main(["--run", str(out)])
    stdout = capsys.readouterr().out
    assert rc == 1
    assert "CHANGED" in stdout
    assert "unsafe" in stdout

    # Invalid hex digest is also rejected.
    meta = json.loads(run_json.read_text(encoding="utf-8"))
    del meta["labels_sha256"]["../secret.txt"]
    meta["labels_sha256"]["labels.csv"] = "not-a-sha256"
    run_json.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    assert provenance.main(["--run", str(out)]) == 1

    # Non-object JSON, corrupt JSON and missing run.json fail cleanly on stderr.
    run_json.write_text("[]", encoding="utf-8")
    assert provenance.main(["--run", str(out)]) == 1
    assert capsys.readouterr().err

    run_json.write_text("{bad json", encoding="utf-8")
    assert provenance.main(["--run", str(out)]) == 1
    assert capsys.readouterr().err

    run_json.unlink()
    assert provenance.main(["--run", str(out)]) == 1
    assert capsys.readouterr().err


def test_python_m_esa_audit_provenance_cli(sample_run: tuple[Path, Path]) -> None:
    _, out = sample_run
    proc = subprocess.run(
        [sys.executable, "-m", "esa_audit.provenance", "--run", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "Summary:" in proc.stdout
    assert "0 changed, 0 missing, 0 unrecorded" in proc.stdout
