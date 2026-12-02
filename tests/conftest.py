"""Barreiras para manter a suite pytest estritamente offline."""

from __future__ import annotations

import pytest

from tools import windows_media


@pytest.fixture(autouse=True)
def bloquear_backend_gsmtc_real(monkeypatch):
    """Falha antes de WinRT se um teste esquecer de injetar um backend falso.

    Os testes de selecao usam ``_pause_with_manager`` com sessoes sinteticas;
    um teste do ponto de entrada pode substituir ``_pause`` explicitamente.
    """

    async def backend_bloqueado():
        pytest.fail("Backend GSMTC real bloqueado no pytest; injete sessoes sinteticas.")

    monkeypatch.setattr(windows_media, "_pause", backend_bloqueado)
