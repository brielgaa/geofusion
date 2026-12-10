"""Proteções do demo/run_demo.py contra exclusão e sobrescrita indevidas."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from demo import run_demo
from demo.run_demo import MARKER, REPO, prepare_workspace, validate_metrics_output, validate_workspace


@pytest.mark.parametrize("target", [
    REPO,
    REPO.parent,
    Path(REPO.anchor),
    REPO / "demo",
    REPO / "src",
    REPO / "data",
    REPO / "data" / "processed",
    REPO / "docs" / "img",
    REPO / "tests",
    REPO / ".git",
    REPO / "outro_workspace",
])
def test_workspace_refuses_repository_its_ancestors_and_protected_paths(target):
    with pytest.raises(SystemExit):
        validate_workspace(target)


def test_workspace_refuses_home_directory():
    with pytest.raises(SystemExit):
        validate_workspace(Path.home())


def test_workspace_refuses_existing_directory_without_marker(tmp_path):
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "keep.txt").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit):
        prepare_workspace(existing)
    assert (existing / "keep.txt").exists()


def test_workspace_refuses_existing_file(tmp_path):
    target = tmp_path / "file"
    target.write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit):
        validate_workspace(target)
    assert target.read_text(encoding="utf-8") == "x"


def test_workspace_marker_must_be_a_file(tmp_path):
    target = tmp_path / "ws"
    (target / MARKER).mkdir(parents=True)
    with pytest.raises(SystemExit):
        validate_workspace(target)


def test_symlinked_workspace_is_judged_by_its_target(tmp_path):
    link = tmp_path / "link"
    link.symlink_to(REPO / "data", target_is_directory=True)
    with pytest.raises(SystemExit):
        validate_workspace(link)


def test_marked_workspace_outside_repository_is_recreated(tmp_path):
    workspace = tmp_path / "ws"
    prepare_workspace(workspace)
    (workspace / "stale.txt").write_text("old", encoding="utf-8")
    prepare_workspace(workspace)
    assert (workspace / MARKER).is_file()
    assert not (workspace / "stale.txt").exists()
    assert (workspace / "src" / "transform.py").exists()


def test_default_workspace_location_is_allowed(monkeypatch, tmp_path):
    # Simula um repositório em tmp_path para não depender do estado de demo/workspace/.
    monkeypatch.setattr(run_demo, "REPO", tmp_path)
    monkeypatch.setattr(run_demo, "ALLOWED_WORKSPACE_ROOT_IN_REPO", tmp_path / "demo" / "workspace")
    default = tmp_path / "demo" / "workspace"
    assert run_demo.validate_workspace(default) == default.resolve()
    assert run_demo.validate_workspace(default / "seed-2") == (default / "seed-2").resolve()


@pytest.mark.parametrize("target", [
    REPO / "README.md",
    REPO / "requirements.txt",
    REPO / "metrics.json",
    REPO / "src" / "metrics.json",
    REPO / "docs" / "metrics.json",
    REPO / "data" / "processed" / "metrics.json",
    REPO / "demo" / "metrics.json",
    REPO / ".github" / "metrics.json",
])
def test_metrics_output_refuses_protected_repository_paths(target):
    with pytest.raises(SystemExit):
        validate_metrics_output(target)


def test_metrics_output_requires_json_suffix(tmp_path):
    with pytest.raises(SystemExit):
        validate_metrics_output(tmp_path / "metrics.txt")


def test_metrics_output_refuses_existing_unrelated_file(tmp_path):
    target = tmp_path / "config.json"
    target.write_text(json.dumps({"important": True}), encoding="utf-8")
    with pytest.raises(SystemExit):
        validate_metrics_output(target)
    assert json.loads(target.read_text(encoding="utf-8")) == {"important": True}


def test_metrics_output_refuses_directory_and_symlink(tmp_path):
    directory = tmp_path / "out.json"
    directory.mkdir()
    with pytest.raises(SystemExit):
        validate_metrics_output(directory)
    real = tmp_path / "real.json"
    real.write_text(json.dumps({"dataset": "synthetic", "routing": {}}), encoding="utf-8")
    link = tmp_path / "link.json"
    link.symlink_to(real)
    with pytest.raises(SystemExit):
        validate_metrics_output(link)


def test_metrics_output_allows_new_file_and_previous_demo_metrics(tmp_path):
    new = tmp_path / "out" / "metrics.json"
    assert validate_metrics_output(new) == new.resolve()
    previous = tmp_path / "previous.json"
    previous.write_text(json.dumps({"dataset": "synthetic", "routing": {}}), encoding="utf-8")
    assert validate_metrics_output(previous) == previous.resolve()


def test_main_validates_paths_before_touching_anything(tmp_path):
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "keep.txt").write_text("x", encoding="utf-8")
    protected_output = tmp_path / "config.json"
    protected_output.write_text("{}", encoding="utf-8")
    ok_workspace = tmp_path / "ws"
    with pytest.raises(SystemExit):
        run_demo.main(["--workspace", str(ok_workspace), "--metrics-output", str(protected_output)])
    assert not ok_workspace.exists()  # nada foi criado antes da validação
    with pytest.raises(SystemExit):
        run_demo.main(["--workspace", str(existing)])
    assert (existing / "keep.txt").exists()
