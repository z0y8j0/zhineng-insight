from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


BACKEND_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_ROOT = BACKEND_ROOT.parent
APP_DATA_ROOT = EXAMPLE_ROOT / "应用数据"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env.local", env_file_encoding="utf-8", extra="ignore"
    )

    app_host: str = "127.0.0.1"
    app_port: int = 8010
    frontend_origin: str = "http://127.0.0.1:5175"
    neo4j_url: str = "http://127.0.0.1:7474"
    neo4j_database: str = "neo4j"
    neo4j_user: str = "neo4j"
    neo4j_password: str
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_database: str = "career_insight"
    mysql_user: str = "career_insight_app"
    mysql_password: str
    agent_provider: str = "rules"
    agent_base_url: str = ""
    agent_chat_path: str = "/api/chat"
    agent_api_key: str = ""
    agent_timeout_seconds: int = 60
    auth_secret: str
    auth_token_hours: int = 12
    personal_username: str = "user"
    personal_password: str
    admin_username: str = "admin"
    admin_password: str

    @property
    def mysql_url(self) -> str:
        return URL.create(
            "mysql+pymysql",
            username=self.mysql_user,
            password=self.mysql_password,
            host=self.mysql_host,
            port=self.mysql_port,
            database=self.mysql_database,
            query={"charset": "utf8mb4"},
        ).render_as_string(hide_password=False)


settings = Settings()

for directory in ("uploads", "reports", "logs", "derived", "backups", "quality"):
    (APP_DATA_ROOT / directory).mkdir(parents=True, exist_ok=True)
