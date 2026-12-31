"""Keep offline tests independent of local credentials."""
import socket

import pytest
import streamlit as st
from services import access, jobs, llm_service as service


@pytest.fixture
def operator():
    return True


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path, operator):
    def block_network(*args, **kwargs):
        raise AssertionError("Offline test attempted an external connection")

    monkeypatch.setattr(jobs, "DATABASE", tmp_path / "private" / "test.sqlite3")
    monkeypatch.setattr(socket, "create_connection", block_network)
    monkeypatch.setattr(access, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(access, "secret", lambda name: None)
    for name in (*access.DEFAULTS, "HR_EMAILS", "APP_ENV", "DATABASE_URL", "HISTORY_RETENTION_DAYS"):
        monkeypatch.delenv(name, raising=False)
    # Existing backend and dashboard tests run as a fictional approved operator.
    # Security tests exercise the actual authorization checks separately.
    if operator:
        monkeypatch.setattr(access, "identity", lambda: "test-hr")
        st.session_state.clear()
        st.session_state["_owner"] = "test-hr"
    monkeypatch.setattr(service, "_deadlines", {})
    monkeypatch.setattr(service, "_next_start", {})
    monkeypatch.setenv("GROQ_REQUEST_INTERVAL_SECONDS", "0")
    for name in ("GROQ_API_KEY", "GROQ_MODEL", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "offline")
    clients = (service.groq_client, service.get_client)
    for client in clients:
        client.cache_clear()
    yield
    for client in clients:
        client.cache_clear()
