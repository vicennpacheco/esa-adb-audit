import hashlib
import io
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from esa_audit.cli import main


def _write_archive(path: Path, channels_csv: bytes, channel_dfs: dict[str, pd.DataFrame]) -> str:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("ESA-Mission1/labels.csv", b"ID,Channel,StartTime,EndTime\n")
        archive.writestr(
            "ESA-Mission1/anomaly_types.csv",
            b"ID,Class,Subclass,Category,Dimensionality,Locality,Length\n",
        )
        archive.writestr("ESA-Mission1/channels.csv", channels_csv)
        for name, df in channel_dfs.items():
            buf = io.BytesIO()
            df.to_pickle(buf, compression="zip")
            archive.writestr(f"ESA-Mission1/channels/{name}.zip", buf.getvalue())
    return hashlib.md5(path.read_bytes()).hexdigest()


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == "esa-audit 0.1.0"


def test_no_arguments_prints_help(capsys):
    assert main([]) == 0
    output = capsys.readouterr().out
    assert "usage: esa-audit" in output
    assert "prepare" in output


def test_prepare_only_converts_target_channels(tmp_path, monkeypatch, capsys):
    channels_csv = (
        b"Channel,Subsystem,Physical Unit,Group,Target,Categorical\n"
        b"channel_41,S1,V,G1,YES,NO\n"
        b"channel_42,S1,V,G1,NO,NO\n"
    )
    idx = pd.date_range("2007-01-01", periods=2, freq="s")
    zip_path = tmp_path / "ESA-Mission1.zip"
    md5 = _write_archive(
        zip_path,
        channels_csv,
        {
            "channel_41": pd.DataFrame({"channel_41": [1.0, 2.0]}, index=idx),
            "channel_42": pd.DataFrame({"channel_42": [3.0, 4.0]}, index=idx),
        },
    )
    monkeypatch.setattr("esa_audit.cli.MISSION_MD5", {"mission1": md5})
    out = tmp_path / "mission1"

    code = main(["prepare", "--zip", str(zip_path), "--mission", "mission1", "--out", str(out)])

    assert code == 0
    assert (out / "labels.csv").exists()
    assert (out / "channels.csv").exists()
    assert (out / "channels" / "channel_41.parquet").exists()
    assert not (out / "channels" / "channel_42.parquet").exists()
    output = capsys.readouterr().out
    assert "CSV files: 3" in output
    assert "Target channels: 1" in output
    assert str(out) in output
    assert str(out / "channels") in output


def test_prepare_md5_mismatch_writes_nothing(tmp_path, monkeypatch, capsys):
    idx = pd.date_range("2007-01-01", periods=2, freq="s")
    zip_path = tmp_path / "ESA-Mission1.zip"
    _write_archive(
        zip_path,
        b"Channel,Subsystem,Physical Unit,Group,Target,Categorical\nchannel_41,S1,V,G1,YES,NO\n",
        {"channel_41": pd.DataFrame({"channel_41": [1.0, 2.0]}, index=idx)},
    )
    monkeypatch.setattr("esa_audit.cli.MISSION_MD5", {"mission1": "0" * 32})
    out = tmp_path / "mission1"

    code = main(["prepare", "--zip", str(zip_path), "--mission", "mission1", "--out", str(out)])

    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "MD5" in captured.err
    assert "Traceback" not in captured.err
    assert not out.exists()
