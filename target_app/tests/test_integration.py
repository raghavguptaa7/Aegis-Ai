import requests


def test_service_integration():
    resp = requests.get("http://localhost:5000/health", timeout=3)
    assert resp.status_code == 200
    assert resp.json().get("status") == "healthy"
