import os
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "ArcheroArmory")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./archero_armory.db")
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "8092"))


settings = Settings()
