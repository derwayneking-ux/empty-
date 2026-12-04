import pytest

from atlas_core.config import Settings
from atlas_core.db import Database
from atlas_core.engine import Engine
from atlas_core.providers import ModelRouter, ScriptedProvider
from atlas_core.security import AuditLog, Redactor


@pytest.fixture
def settings(tmp_path):
    ws = tmp_path / "workspace"
    ws.mkdir()
    s = Settings.from_env({
        "ASSISTANT_DATA_DIR": str(tmp_path / "data"),
        "ASSISTANT_WORKSPACE": str(ws),
        "ASSISTANT_READ_ROOTS": str(tmp_path),
        "GROQ_API_KEY": "gsk_testkeytestkeytestkeytestkey1234",
    })
    return s


@pytest.fixture
def scripted():
    return ScriptedProvider()


@pytest.fixture
def make_engine(settings, scripted):
    created = []

    def _make(provider=None):
        db = Database(settings.db_path)
        audit = AuditLog(db, Redactor(settings.secret_values()))
        eng = Engine(settings, db, audit, ModelRouter(settings, override=provider or scripted))
        created.append(db)
        return eng

    yield _make
    for db in created:
        db.close()
