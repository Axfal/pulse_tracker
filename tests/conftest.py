"""Shared pytest fixtures for Pulse Tracker."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pulse_tracker.core.auth import AuthService
from pulse_tracker.core.database import DatabaseManager
from pulse_tracker.tracking.screenshot import ScreenshotVault


@pytest.fixture()
def db(tmp_path: Path) -> DatabaseManager:
    manager = DatabaseManager(tmp_path / "pulse_test.db")
    yield manager
    manager.close()


@pytest.fixture()
def auth_service(db: DatabaseManager) -> AuthService:
    return AuthService(db)


@pytest.fixture()
def vault(tmp_path: Path) -> ScreenshotVault:
    return ScreenshotVault(tmp_path / "screenshots")
