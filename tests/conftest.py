"""Keep offline tests independent of local credentials."""
import socket

import pytest
from services import llm_service as service


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    def block_network(*args, **kwargs):
        raise AssertionError("Offline test attempted an external connection")

    monkeypatch.setattr(socket, "create_connection", block_network)
    monkeypatch.setattr(service, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(service, "_deadlines", {})
    for name in ("GROQ_API_KEY", "GROQ_MODEL", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "offline")
    clients = (service.groq_client, service.get_client)
    for client in clients:
        client.cache_clear()
    yield
    for client in clients:
        client.cache_clear()
