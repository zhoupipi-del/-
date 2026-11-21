"""跨域配置的回归测试。

这块原先只有手动验证过。它恰恰是最容易被改回去的——有人为了调试跨域
把 `allow_credentials` 改成 True，本地一切正常，没有任何测试会红，而
线上一旦 `ALLOWED_ORIGINS` 又被配成 `*`，就是任意站点带凭证跨域。

所以这里钉死三件事：
1. `allow_credentials` 必须是 False；
2. `*` + 凭证模式的危险组合在响应头上构不成（不回显攻击者的 Origin）；
3. `APP_ENV=prod` 配了 `*` 必须拒绝启动。
"""

from __future__ import annotations

import importlib

import pytest
from fastapi.middleware.cors import CORSMiddleware


def _cors_options(monkeypatch, origins: str):
    """按给定的 ALLOWED_ORIGINS 重载模块，返回 CORSMiddleware 的实参。"""
    monkeypatch.setenv("ALLOWED_ORIGINS", origins)
    monkeypatch.setenv("SECRET_KEY", "test-only")
    import app.main
    import app.settings

    importlib.reload(app.settings)
    main = importlib.reload(app.main)
    for middleware in main.app.user_middleware:
        if middleware.cls is CORSMiddleware:
            return main.app, middleware.kwargs
    pytest.fail("没找到 CORSMiddleware")


def test_不开凭证模式(monkeypatch):
    """认证走 Authorization: Bearer，不用 cookie，开着只有坏处。"""
    _, options = _cors_options(monkeypatch, "https://rencai.example.edu.cn")
    assert options["allow_credentials"] is False


def test_配了星号也不回显攻击者的_origin(monkeypatch):
    """Starlette 在 allow_credentials=True 且 origins 为 * 时，会把请求的
    Origin 原样回显并带 allow-credentials: true。关掉凭证模式之后，
    返回的是字面量 `*`，浏览器不会让别的站点带凭证读响应。
    """
    from fastapi.testclient import TestClient

    monkeypatch.setenv("AUTO_CREATE_TABLES", "1")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    application, _ = _cors_options(monkeypatch, "*")

    response = TestClient(application).get(
        "/health", headers={"Origin": "https://evil.example"}
    )
    assert response.headers.get("access-control-allow-origin") != "https://evil.example"
    assert response.headers.get("access-control-allow-credentials") is None


def test_生产环境配星号拒绝启动(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    monkeypatch.setenv("APP_ENV", "prod")
    import app.settings

    settings = importlib.reload(app.settings)
    with pytest.raises(RuntimeError, match="不能包含"):
        settings.require_safe_cors()


def test_生产环境配真实域名可以启动(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://rencai.example.edu.cn")
    monkeypatch.setenv("APP_ENV", "prod")
    import app.settings

    settings = importlib.reload(app.settings)
    settings.require_safe_cors()  # 不抛就算过


def test_开发环境配星号只警告(monkeypatch, caplog):
    """别挡住本地开发。"""
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    monkeypatch.delenv("APP_ENV", raising=False)
    import app.settings

    settings = importlib.reload(app.settings)
    with caplog.at_level("WARNING"):
        settings.require_safe_cors()
    assert any("*" in record.message for record in caplog.records)


@pytest.fixture(autouse=True)
def _restore_modules():
    """这个模块会 reload app.main / app.settings，跑完要还原，
    否则后面的测试拿到的是被改过环境变量的实例。"""
    yield
    import app.main
    import app.settings

    importlib.reload(app.settings)
    importlib.reload(app.main)
