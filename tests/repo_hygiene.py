import subprocess
from pathlib import Path

FORBIDDEN_EXTENSIONS = {
    # Data
    ".zip",
    ".parquet",
    ".pkl",
    ".pickle",
    ".htm",
    ".npy",
    ".npz",
    # Models
    ".safetensors",
    ".pt",
    ".onnx",
    # Operator databases and logs
    ".sqlite",
    ".db",
    ".log",
    # Keys
    ".pem",
    ".key",
}
MAX_SIZE = 1_000_000


def find_problems(files: list[tuple[str, int]]) -> list[str]:
    problems = []
    for path, size in files:
        name = Path(path).name.lower()
        reasons = []
        if Path(path).suffix.lower() in FORBIDDEN_EXTENSIONS:
            reasons.append("forbidden extension")
        if name.startswith(".env") or ".sqlite" in name or ".db-" in name:
            reasons.append("settings or operator database")
        if size > MAX_SIZE:
            reasons.append(f"size {size} exceeds {MAX_SIZE} bytes")
        if reasons:
            problems.append(f"{path}: {', '.join(reasons)}")
    return problems


def tracked_files() -> list[tuple[str, int]]:
    root = Path(__file__).resolve().parents[1]
    output = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout
    files = []
    for name in output.decode("utf-8").split("\0"):
        if not name:
            continue
        path = root / name
        if path.exists():
            files.append((name, path.stat().st_size))
    return files
