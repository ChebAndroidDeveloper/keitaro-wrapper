from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import main
import storage
from tracker import DemoAPI


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'integration.db'}")
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(storage, "engine", engine)
    monkeypatch.setattr(main, "tracker", None)
    monkeypatch.setattr(main, "mode", "demo")
    command.upgrade(Config(str(Path(__file__).with_name("alembic.ini"))), "head")
    with TestClient(main.app, base_url="http://localhost") as client:
        yield client
    engine.dispose()


def create(client, country="au"):
    return client.post("/api/campaigns", json={
        "name": "Test campaign", "country": country, "offer_id": 101,
        "domain_id": 1, "group_id": 1, "traffic_source_id": 1,
    })


def load(client, campaign):
    response = client.get(f"/api/campaigns/{campaign}/streams")
    assert response.status_code == 200, response.text
    return response.json()


def action(client, stream, command, action=None, offer_id=None):
    payload = {"action": action, "offer_id": offer_id} if action else {}
    response = client.post(f"/api/streams/{stream}/{command}", json=payload)
    assert response.status_code == 200, response.text


def offers(client, campaign):
    return {o["offer_id"]: o for o in load(client, campaign)[1]["offers"]}


def test_create_campaign_and_ordered_flows(client):
    assert create(client, country="ZZ").status_code == 422
    assert client.get("/").status_code == 200
    response = create(client)
    assert response.status_code == 201, response.text
    cid = response.json()["id"]
    flows = load(client, cid)
    assert len(flows) == 2 and not flows[0]["editable"] and flows[1]["editable"]
    with Session(main.engine) as db:
        api = DemoAPI(db)
        campaign = api.request("GET", f"/campaigns/{cid}")
        first, second = api.request("GET", f"/campaigns/{cid}/streams")
        assert (campaign["domain_id"], campaign["group_id"], campaign["traffic_source_id"]) == (1, "1", 1)
        assert campaign["state"] == "active"
        assert first["position"] == 1 and first["action_payload"] == "https://www.google.com/"
        assert first["filters"] == [{"name": "country", "mode": "accept", "payload": ["AU"]}]
        assert second["type"] == "default" and second["offers"][0]["offer_id"] == 101


def test_draft_publish_pin_archive_restore_and_cancel(client):
    cid = create(client).json()["id"]
    sid = load(client, cid)[1]["id"]
    for oid in (102, 103, 104):
        action(client, sid, "draft", "add", oid)
    assert [o["share"] for o in offers(client, cid).values()] == [25, 25, 25, 25]
    with Session(main.engine) as db:
        assert len(DemoAPI(db).request("GET", f"/streams/{sid}")["offers"]) == 1
    action(client, sid, "publish")
    action(client, sid, "draft", "pin", 101)
    action(client, sid, "draft", "remove", 104)
    pending = offers(client, cid)
    assert [o["share"] for o in pending.values()] == [25, 38, 37, 0]
    assert pending[104]["removed"]
    action(client, sid, "publish")
    with Session(main.engine) as db:
        remote = DemoAPI(db).request("GET", f"/streams/{sid}")["offers"]
        assert {(o["offer_id"], o["share"]) for o in remote} == {(101, 25), (102, 38), (103, 37)}
    action(client, sid, "draft", "restore", 104)
    assert offers(client, cid)[104]["share"] == 25
    action(client, sid, "cancel")
    assert offers(client, cid)[104]["removed"]
    action(client, sid, "draft", "restore", 104)
    action(client, sid, "publish")
    assert not offers(client, cid)[104]["removed"]


def test_external_change_conflicts_then_imports_archived_offer(client):
    cid = create(client).json()["id"]
    sid = load(client, cid)[1]["id"]
    action(client, sid, "draft", "add", 102)
    action(client, sid, "publish")
    action(client, sid, "draft", "add", 103)
    with Session(main.engine) as db:
        DemoAPI(db).request("PUT", f"/streams/{sid}", {
            "offers": [{"offer_id": 101, "share": 100, "state": "active"}],
        })
        db.commit()
    assert load(client, cid)[1]["conflict"]
    assert client.post(f"/api/streams/{sid}/publish", json={}).status_code == 409
    action(client, sid, "cancel")
    restored = offers(client, cid)
    assert restored[102]["removed"] and 103 not in restored


def test_remove_and_restore_the_last_offer(client):
    cid = create(client).json()["id"]
    sid = load(client, cid)[1]["id"]
    action(client, sid, "draft", "remove", 101)
    action(client, sid, "publish")
    with Session(main.engine) as db:
        assert DemoAPI(db).request("GET", f"/streams/{sid}")["offers"] == []
    assert offers(client, cid)[101]["removed"]
    action(client, sid, "draft", "restore", 101)
    action(client, sid, "publish")
    assert offers(client, cid)[101]["share"] == 100


def test_live_client_supplies_required_group_type(monkeypatch):
    import httpx
    from tracker import KeitaroAPI

    monkeypatch.setenv("KEITARO_URL", "https://tracker.example")
    monkeypatch.setenv("KEITARO_API_KEY", "test-key")
    api = KeitaroAPI()
    api.client.close()

    def respond(request):
        assert request.method == "GET"
        assert request.url.path == "/admin_api/v1/groups"
        assert request.url.params["type"] == "campaigns"
        assert request.headers["Api-Key"] == "test-key"
        return httpx.Response(200, json=[{"id": 1, "name": "Тест", "type": "campaigns"}])

    with httpx.Client(base_url="https://tracker.example/admin_api/v1",
                      headers={"Api-Key": "test-key"}, transport=httpx.MockTransport(respond)) as client:
        api.client = client
        assert api.request("GET", "/groups")[0]["id"] == 1
