import os

os.environ["DATABASE_URL"] = "sqlite:///./test_archero_armory.db"

from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app


def test_health_and_dashboard():
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        response = client.get("/")
        assert response.status_code == 200
        assert "ArcheroArmory" in response.text
        assert "Dashboard" in response.text
    Base.metadata.drop_all(bind=engine)
