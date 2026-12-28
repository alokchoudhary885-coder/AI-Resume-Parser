"""Keep offline tests independent of local credentials."""
import pytest
from services import llm_service as service


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setattr(service, "_deadlines", {})
    for name in ("GROQ_API_KEY", "GROQ_MODEL", "GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "offline")
    service.groq_client.cache_clear()
    yield
    service.groq_client.cache_clear()
