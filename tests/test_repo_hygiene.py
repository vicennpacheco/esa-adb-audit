import subprocess

from repo_hygiene import find_problems, tracked_files


def test_flags_data_files_case_insensitive():
    assert len(find_problems([("data/ESA-Mission1.ZIP", 10), ("a/b.parquet", 10)])) == 2


def test_flags_models_databases_logs_and_keys():
    names = ["m.safetensors", "tips.sqlite", "run.log", "server.pem"]
    assert len(find_problems([(name, 10) for name in names])) == 4


def test_flags_secret_settings_and_database_leftovers():
    names = [".env", "tools/.env.local", "data/tool.sqlite-wal", "tool.sqlite.tips.json"]
    assert len(find_problems([(name, 10) for name in names])) == 4


def test_size_limit_boundary():
    assert find_problems([("docs/a.md", 1_000_000)]) == []
    assert len(find_problems([("docs/a.md", 1_000_001)])) == 1


def test_repository_is_clean():
    assert find_problems(tracked_files()) == []


def test_tracked_text_files_use_lf():
    out = subprocess.run(
        ["git", "ls-files", "--eol"], capture_output=True, text=True, check=True
    ).stdout
    assert [line for line in out.splitlines() if line.startswith(("i/crlf", "i/mixed"))] == []
