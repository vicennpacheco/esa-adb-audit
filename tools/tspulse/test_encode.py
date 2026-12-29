"""Synthetic checks of the extraction. The last ones need the model: set TEST_TSPULSE=1."""

import os
import subprocess
import sys
from pathlib import Path

import encode
import numpy as np
import pytest

needs_model = pytest.mark.skipif(os.getenv("TEST_TSPULSE") != "1", reason="requires model weights")


def write(folder: Path, alerts: np.ndarray, examples: np.ndarray) -> Path:
    folder.mkdir(parents=True)
    np.savez(folder / "cells.npz", alerts=alerts, examples=examples, origin="{}")
    return folder


def noise(count: int, seed: int = 0) -> np.ndarray:
    return np.random.default_rng(seed).normal(size=(count, 512, 2)).astype("float32")


def fake(values, mask):
    """Return the mean of the known cells of each channel."""
    return np.repeat(values.sum(axis=0) / mask.sum(axis=0), 240).astype("float32")


@pytest.fixture
def fake_model(monkeypatch):
    calls = []

    def encoder(count, threads, offline):
        assert offline

        def run(values, mask):
            calls.append(count)
            return fake(values, mask)

        return run

    monkeypatch.setattr(encode, "load_encoder", encoder)
    return calls


def test_empty_cells_are_masked_and_an_absent_channel_gives_nothing(tmp_path, fake_model):
    alerts = np.ones((2, 512, 2), dtype="float32")
    alerts[0, :500, 0] = np.nan  # Twelve cells are left, and they are ones.
    alerts[1, :, 1] = np.nan
    folder = write(tmp_path / "w", alerts, noise(1))
    encode.main(["--folder", str(tmp_path)])
    saved = np.load(folder / "tspulse.npz")
    assert (saved["alerts"][0] == 1).all()
    assert np.isnan(saved["alerts"][1]).all()
    assert saved["examples"].shape == (1, 480)
    assert saved["alerts"].dtype == np.float32


def test_a_finished_window_is_not_repeated(tmp_path, fake_model):
    write(tmp_path / "a", noise(2), noise(1))
    encode.main(["--folder", str(tmp_path)])
    assert len(fake_model) == 3
    write(tmp_path / "b", noise(1), noise(1))
    encode.main(["--folder", str(tmp_path)])
    assert len(fake_model) == 5
    assert not list(tmp_path.glob("*/partial"))


def test_vectors_of_another_model_are_never_mixed(tmp_path, fake_model):
    folder = write(tmp_path / "a", noise(1), noise(1))
    encode.main(["--folder", str(tmp_path)])
    with np.load(folder / "tspulse.npz") as file:
        saved = dict(file)
    np.savez(folder / "tspulse.npz", **saved | {"revision": "another"})
    with pytest.raises(SystemExit, match="other cells or model"):
        encode.main(["--folder", str(tmp_path)])


def test_two_runs_with_the_same_missing_vector_are_equal(tmp_path, fake_model):
    alerts = noise(1)
    alerts[0, :, 1] = np.nan
    folder = write(tmp_path / "a", alerts, noise(1))
    encode.main(["--folder", str(tmp_path)])
    encode.main(["--folder", str(tmp_path), "--check"])
    assert np.load(folder / "tspulse.npz")["checked"]


def test_vectors_of_other_cells_are_never_mixed(tmp_path, fake_model):
    folder = write(tmp_path / "a", noise(1), noise(1))
    encode.main(["--folder", str(tmp_path)])
    before = (folder / "tspulse.npz").read_bytes()
    np.savez(folder / "cells.npz", alerts=noise(1, seed=5), examples=noise(1), origin="{}")
    with pytest.raises(SystemExit, match="other cells"):
        encode.main(["--folder", str(tmp_path)])
    assert (folder / "tspulse.npz").read_bytes() == before


def test_the_vectors_keep_the_origin_of_their_cells(tmp_path, fake_model):
    folder = write(tmp_path / "a", noise(1), noise(1))
    np.savez(folder / "cells.npz", alerts=noise(1), examples=noise(1), origin='{"window": "a"}')
    encode.main(["--folder", str(tmp_path)])
    assert str(np.load(folder / "tspulse.npz")["origin"]) == '{"window": "a"}'


@pytest.mark.parametrize(
    "wrong",
    [
        np.append(np.ones(479, "float32"), np.float32(np.nan)),
        np.append(np.ones(479, "float32"), np.float32(np.inf)),
        np.ones(1, "float32"),  # NumPy would copy it to the whole row.
    ],
)
def test_a_valid_input_needs_a_whole_finite_output(tmp_path, monkeypatch, wrong):
    folder = write(tmp_path / "a", noise(1), noise(1))
    monkeypatch.setattr(encode, "load_encoder", lambda *_, **__: lambda values, mask: wrong)
    with pytest.raises(SystemExit, match="480 finite"):
        encode.main(["--folder", str(tmp_path)])
    assert not (folder / "tspulse.npz").exists()


def test_the_extraction_works_offline(tmp_path, fake_model, monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    write(tmp_path / "a", noise(1), noise(1))
    encode.main(["--folder", str(tmp_path)])  # `fake_model` checks its own argument.
    assert os.environ["HF_HUB_OFFLINE"] == "1"


def test_the_second_run_marks_the_vectors_only_if_they_are_identical(
    tmp_path, fake_model, monkeypatch
):
    folder = write(tmp_path / "a", noise(1), noise(1))
    encode.main(["--folder", str(tmp_path)])
    assert not np.load(folder / "tspulse.npz")["checked"]

    def slightly(count, threads, offline):
        return lambda values, mask: np.nextafter(fake(values, mask), np.float32(np.inf))

    with monkeypatch.context() as patch:
        patch.setattr(encode, "load_encoder", slightly)
        with pytest.raises(SystemExit, match="differ"):
            encode.main(["--folder", str(tmp_path), "--check"])
    assert not np.load(folder / "tspulse.npz")["checked"]
    encode.main(["--folder", str(tmp_path), "--check"])
    assert np.load(folder / "tspulse.npz")["checked"]


# With the real model and made-up signals.


@pytest.fixture(scope="module")
def model():
    if os.getenv("TEST_TSPULSE") != "1":
        pytest.skip("requires model weights")
    return encode.load_encoder(1, threads=encode.THREADS, offline=True)


def ask(model, signal: np.ndarray) -> np.ndarray:
    values = signal.astype("float32")[:, None]
    return model(values, np.ones_like(values, dtype=bool))


def step(height: float) -> np.ndarray:
    return np.where(np.arange(512) < 256, 0.0, height)


def test_the_model_hardly_sees_the_amplitude(model):
    small, large = ask(model, step(2)), ask(model, step(20))
    spike = np.zeros(512)
    spike[256] = 2
    shape = np.linalg.norm(small - ask(model, spike))
    assert np.linalg.norm(small - large) < 0.01 * shape


@pytest.mark.parametrize("cell", [0, 511])
def test_the_model_sees_a_pulse_at_either_end(model, cell):
    calm = np.random.default_rng(0).normal(size=512)
    pulse = calm.copy()
    pulse[cell] += 20
    assert not np.array_equal(ask(model, calm), ask(model, pulse))


@needs_model
def test_two_processes_give_the_same_vectors(tmp_path):
    folder = write(tmp_path / "a", noise(2), noise(1))
    command = [sys.executable, str(Path(encode.__file__)), "--folder", str(tmp_path)]
    subprocess.run(command, check=True)
    subprocess.run([*command, "--check"], check=True)
    saved = np.load(folder / "tspulse.npz")
    assert saved["checked"] and np.isfinite(saved["alerts"]).all()


@needs_model
def test_without_the_model_in_the_cache_it_fails_instead_of_downloading(tmp_path):
    write(tmp_path / "a", noise(1), noise(1))
    command = [sys.executable, str(Path(encode.__file__)), "--folder", str(tmp_path)]
    environment = os.environ | {"HF_HOME": str(tmp_path / "empty"), "HF_HUB_OFFLINE": "0"}
    environment.pop("HF_HUB_CACHE", None)
    done = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
    assert done.returncode != 0
    assert "offline" in done.stderr or "local" in done.stderr
    assert not list(tmp_path.glob("empty/**/*.safetensors"))
