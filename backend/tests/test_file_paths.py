"""上传目录的路径解析：必须落在 uploads 之内，且不能被同前缀目录骗过。

回归背景：历史实现用 ``str(path).startswith(str(base))`` 判断归属，
``<base>-evil/x.png`` 与 ``<base>`` 前缀相同，会被误判为合法文件。
"""

from __future__ import annotations

from app.core.config import settings
from app.services.files import resolve_upload_path, to_relative_path


def test_regular_file_resolves(tmp_path, monkeypatch):
    base = tmp_path / "uploads"
    base.mkdir()
    target = base / "materials" / "a.png"
    target.parent.mkdir()
    target.write_bytes(b"x")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(base))

    assert resolve_upload_path("materials/a.png") == target.resolve()
    assert resolve_upload_path(str(target)) == target.resolve()


def test_sibling_directory_with_same_prefix_rejected(tmp_path, monkeypatch):
    base = tmp_path / "uploads"
    base.mkdir()
    evil = tmp_path / "uploads-evil"
    evil.mkdir()
    target = evil / "x.png"
    target.write_bytes(b"x")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(base))

    assert resolve_upload_path(str(target)) is None
    assert resolve_upload_path("../uploads-evil/x.png") is None


def test_parent_traversal_rejected(tmp_path, monkeypatch):
    base = tmp_path / "uploads"
    base.mkdir()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(base))

    assert resolve_upload_path("../secret.txt") is None
    assert resolve_upload_path("../../etc/passwd") is None
    assert resolve_upload_path("/etc/passwd") is None


def test_empty_path_returns_none():
    assert resolve_upload_path(None) is None
    assert resolve_upload_path("") is None


def test_relative_path_is_posix(tmp_path, monkeypatch):
    base = tmp_path / "uploads"
    base.mkdir()
    nested = base / "materials"
    nested.mkdir()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(base))

    assert to_relative_path(nested / "a.png") == "materials/a.png"
    # 目录外文件退化为文件名，避免把宿主路径写进数据库
    outside = tmp_path / "x.png"
    outside.write_bytes(b"x")
    assert to_relative_path(outside) == "x.png"
