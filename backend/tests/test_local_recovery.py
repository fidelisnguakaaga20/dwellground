import importlib.util
from pathlib import Path

import pytest


def helper():
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "test_database_helper", root / "scripts/dev_database.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("operation", ["replace", "fsync"])
def test_failed_configuration_save_preserves_existing_credentials(operation, tmp_path, monkeypatch):
    module = helper()
    destination = tmp_path / ".env"
    destination.write_text("synthetic-original\n", encoding="utf-8")

    def fail(*args):
        raise OSError("Synthetic interrupted save")

    monkeypatch.setattr(module.os, operation, fail)
    with pytest.raises(OSError):
        module.atomic_write_env(destination, "synthetic-new\n")
    assert destination.read_text() == "synthetic-original\n"
    assert list(tmp_path.glob("*.tmp")) == []


def test_atomic_configuration_success_has_complete_content(tmp_path):
    module = helper()
    destination = tmp_path / ".env"
    module.atomic_write_env(destination, "synthetic-first\n")
    module.atomic_write_env(destination, "synthetic-second\nlast-complete-line\n")
    assert destination.read_text() == "synthetic-second\nlast-complete-line\n"
    assert list(tmp_path.glob("*.tmp")) == []


def test_existing_cluster_without_configuration_never_generates_replacement_credentials(
    tmp_path, monkeypatch
):
    module = helper()
    data = tmp_path / "data"
    data.mkdir()
    (data / "PG_VERSION").write_text("18")
    monkeypatch.setattr(module, "DATA", data)
    monkeypatch.setattr(module, "ENV_FILE", tmp_path / ".env")
    with pytest.raises(RuntimeError, match="credentials are missing"):
        module.local_credentials()
    assert not (tmp_path / ".env").exists()


def test_truncated_configuration_is_preserved_for_recovery(tmp_path, monkeypatch):
    module = helper()
    destination = tmp_path / ".env"
    content = "DWELLGROUND_DATABASE_URL=postgresql+asyncpg://incomplete"
    destination.write_text(content)
    monkeypatch.setattr(module, "ENV_FILE", destination)
    with pytest.raises(RuntimeError):
        module.local_credentials()
    assert destination.read_text() == content
