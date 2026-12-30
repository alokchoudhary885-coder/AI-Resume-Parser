"""Exercise Windows setup with generated fixtures only."""
import json
from unittest.mock import Mock

import pytest
import tomlkit

import setup_google as setup
from services import access


@pytest.fixture
def sample(tmp_path):
    source = tmp_path / "download.json"
    source.write_text(json.dumps({"web": {
        "client_id": "fictional.apps.googleusercontent.com",
        "client_secret": 'fictional"key',
        "redirect_uris": [setup.CALLBACK],
    }}))
    project = tmp_path / "project"
    folder = project / ".streamlit"
    folder.mkdir(parents=True)
    return source, project, folder / "secrets.toml"


def test_configure_and_rotate(sample, monkeypatch, capsys):
    source, project, target = sample
    ask = Mock(return_value="hr@example.invalid")
    assert setup.configure(source, ask, project)
    doc = tomlkit.parse(target.read_text())
    monkeypatch.setattr(access, "secret", doc.get)
    assert access.google_ready()
    assert doc["HR_EMAILS"] == "hr@example.invalid"
    assert doc["auth"]["client_secret"] == 'fictional"key'
    assert doc["auth"]["redirect_uri"] == "http://localhost:8501/oauth2callback"
    assert len(doc["auth"]["cookie_secret"]) >= 64
    target.write_text('GROQ_API_KEY = "offline"\nGEMINI_API_KEY = "offline"\n' + target.read_text())
    assert setup.configure(source, ask, project)
    updated = tomlkit.parse(target.read_text())
    assert updated["auth"]["cookie_secret"] != doc["auth"]["cookie_secret"]
    assert updated["GROQ_API_KEY"] == updated["GEMINI_API_KEY"] == "offline"
    ask.assert_called_once()
    assert capsys.readouterr() == ("", "")


def test_existing_env(sample):
    source, project, target = sample
    (project / ".env").write_text("HR_EMAILS=hr@example.invalid")
    assert setup.configure(source, pytest.fail, project)
    assert "HR_EMAILS" not in tomlkit.parse(target.read_text())


@pytest.mark.parametrize("value", ["private-marker", '{"installed":{}}', '{"web":{}}',
    '{"web":{"client_id":"test.apps.googleusercontent.com","client_secret":"private-marker","redirect_uris":[]}}'])
def test_invalid_file_preserves_settings(sample, value, monkeypatch, capsys):
    source, project, target = sample
    target.write_text("# preserved")
    source.write_text(value)
    monkeypatch.setattr(setup, "setup", lambda: setup.configure(source, pytest.fail, project))
    assert setup.main() == 1
    assert "private-marker" not in str(capsys.readouterr())
    assert target.read_text() == "# preserved"


def test_picker_cancel(monkeypatch):
    window = Mock()
    monkeypatch.setattr(setup.tk, "Tk", lambda: window)
    monkeypatch.setattr(setup.filedialog, "askopenfilename", lambda **kwargs: "")
    monkeypatch.setattr(setup, "configure", pytest.fail)
    assert setup.main() == 1
    window.destroy.assert_called_once()


def test_email_cancel_and_invalid_toml(sample, monkeypatch, capsys):
    source, project, target = sample
    assert not setup.configure(source, lambda: None, project)
    assert not target.exists()
    target.write_text("private-marker = [")
    monkeypatch.setattr(setup, "setup", lambda: setup.configure(source, pytest.fail, project))
    assert setup.main() == 1
    assert "private-marker" not in str(capsys.readouterr())
    assert target.read_text() == "private-marker = ["
