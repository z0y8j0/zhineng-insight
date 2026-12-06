from pathlib import Path
import importlib.util
from types import SimpleNamespace

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.config import Settings


ROOT = Path(__file__).resolve().parents[1]


def test_full_migration_chain_can_initialize_an_empty_database():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        assert {"app_users", "dataset_revisions", "resume_profiles"} <= set(inspect(connection).get_table_names())
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "20260807_03"
        # Re-running setup must keep the same schema and migration revision.
        command.upgrade(config, "head")


def test_mysql_url_preserves_password_punctuation():
    settings = Settings(
        _env_file=None,
        mysql_password="a@b:/?#%c",
        neo4j_password="test",
        auth_secret="test-secret",
        personal_password="test",
        admin_password="test",
    )
    assert make_url(settings.mysql_url).password == "a@b:/?#%c"


def test_initializer_rejects_invalid_database_before_connecting(monkeypatch):
    spec = importlib.util.spec_from_file_location("init_mysql", ROOT / "scripts/init_mysql.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    import pymysql

    def unexpected_connection(**kwargs):
        pytest.fail("Invalid input must be rejected before connecting")

    monkeypatch.setattr(pymysql, "connect", unexpected_connection)
    with pytest.raises(ValueError, match="MYSQL_DATABASE"):
        module.provision_database(SimpleNamespace(mysql_database="bad`name"), "test")
