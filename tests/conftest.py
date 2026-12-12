"""Shared fixtures."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from .synthetic import FakeClient


@pytest.fixture
def fake_client():
    """Replace the network client with the synthetic one."""
    client = FakeClient()
    with patch("custom_components.nuclear_whatif.coordinator.DataClient", return_value=client):
        yield client


@pytest.fixture
def no_worker():
    """Do not start the background worker automatically; tests drive it by hand."""
    with patch("custom_components.nuclear_whatif.coordinator.WhatIfCoordinator.start"):
        yield
