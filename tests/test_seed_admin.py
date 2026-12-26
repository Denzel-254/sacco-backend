from types import SimpleNamespace
from unittest.mock import Mock

from scripts import seed_admin


def test_seed_admin_skips_existing_admin_without_bootstrap_credentials(
    monkeypatch, capsys
):
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    db = Mock()
    db.scalar.return_value = SimpleNamespace(email="owner@example.com")
    monkeypatch.setattr(seed_admin, "SessionLocal", lambda: db)

    assert seed_admin.main() == 0

    assert "Admin already exists" in capsys.readouterr().out
    db.add.assert_not_called()
    db.close.assert_called_once()


def test_seed_admin_requires_bootstrap_credentials_when_admin_is_missing(
    monkeypatch, capsys
):
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    db = Mock()
    db.scalar.return_value = None
    monkeypatch.setattr(seed_admin, "SessionLocal", lambda: db)

    assert seed_admin.main() == 1

    assert "set ADMIN_EMAIL and ADMIN_PASSWORD" in capsys.readouterr().err
    db.add.assert_not_called()
    db.close.assert_called_once()
