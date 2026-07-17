import pytest


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/", "/heroes", "/rune-catalog", "/runes", "/equipment", "/relics", "/pets", "/builds", "/rune-upgrade-planner", "/imports", "/catalog-sources", "/catalog-import-review", "/catalog-conflicts", "/settings", "/docs"])
def test_main_pages(client, path):
    response = client.get(path)
    assert response.status_code == 200


def test_unknown_route_is_404(client):
    assert client.get("/not-a-real-page").status_code == 404
