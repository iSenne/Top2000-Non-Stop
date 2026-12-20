import socket

from fastapi.testclient import TestClient

from app import main


async def _noop() -> None:
    return None


def test_healthz_answers_without_network(monkeypatch):
    for target in (main.manager, main.mqtt_bridge):
        monkeypatch.setattr(target, "start", _noop)
        monkeypatch.setattr(target, "stop", _noop)

    def no_network(*args, **kwargs):
        raise AssertionError("/healthz must not open a connection")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(main.manager, "get_snapshot", no_network)
    with TestClient(main.app) as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
