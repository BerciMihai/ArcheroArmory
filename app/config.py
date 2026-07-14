import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "ArcheroArmory")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./archero_armory.db")
    host: str = os.getenv("HOST", "0.0.0.0")
    port: int = int(os.getenv("PORT", "8092"))
    catalog_admin_enabled: bool = os.getenv("CATALOG_ADMIN", "false").lower() in {"1", "true", "yes", "on"}
    commit_catalog_source_snapshots: bool = os.getenv("COMMIT_CATALOG_SOURCE_SNAPSHOTS", "false").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }

    @property
    def safe_database_label(self) -> str:
        if self.database_url.startswith("sqlite:///"):
            return f"SQLite · {Path(self.database_url.removeprefix('sqlite:///')).name}"
        scheme = self.database_url.split(":", 1)[0] or "database"
        return f"{scheme} · connection details hidden"


settings = Settings()
