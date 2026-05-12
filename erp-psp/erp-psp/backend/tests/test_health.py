from app.main import app


def test_api_status_route_is_registered() -> None:
    paths = {route.path for route in app.routes}
    assert "/api/v1/status" in paths
