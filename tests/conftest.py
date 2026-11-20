import pytest


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    """测试不联网：关闭机器翻译。"""
    monkeypatch.setenv("RH_TRANSLATE", "none")
