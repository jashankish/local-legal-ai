"""Every setting documented in .env.example must actually take effect."""

import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Read by shell scripts, Compose or the model server rather than the application.
ELSEWHERE = {"DOCKER_MODEL_ENDPOINT", "DOCKER_MODEL_NAME", "INBOX_HOST_DIR"}


def documented():
    with open(os.path.join(ROOT, ".env.example"), encoding="utf-8") as handle:
        return dict(re.findall(r"^#? ?([A-Z][A-Z0-9_]+)=(.*)$", handle.read(), re.M))


def variable(name, field):
    alias = field.validation_alias
    return alias if isinstance(alias, str) else name.upper()


@pytest.fixture
def Settings(client):  # importing the config needs the test SECRET_KEY the client fixture sets
    from backend.config import Settings

    return Settings


def test_documented_variables_are_settings(Settings):
    known = {variable(name, field) for name, field in Settings.model_fields.items()}
    unknown = set(documented()) - known - ELSEWHERE
    assert not unknown, f".env.example documents variables the application never reads: {sorted(unknown)}"


def test_env_file_values_take_effect(Settings, tmp_path, monkeypatch):
    changed = {"JWT_ALGORITHM": "HS512", "CHROMADB_COLLECTION": "other_library", "OCR_LANGUAGE": "deu",
               "OCR_DPI": "150", "APP_DB_PATH": "elsewhere/app.db", "LOGIN_MAX_FAILURES": "9"}
    for name in changed:
        monkeypatch.delenv(name, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("SECRET_KEY=a-long-random-value-0123456789\n"
                        + "".join(f"{name}={value}\n" for name, value in changed.items()))
    loaded = Settings(_env_file=str(env_file))
    assert loaded.algorithm == "HS512"
    assert loaded.chromadb_collection_name == "other_library"
    assert (loaded.ocr_language, loaded.ocr_dpi) == ("deu", 150)
    assert loaded.app_db_path == "elsewhere/app.db"
    assert loaded.login_max_failures == 9
