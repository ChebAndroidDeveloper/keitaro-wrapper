from pathlib import Path
from urllib.parse import urlsplit
from threading import Lock
from typing import Annotated, Literal
import os
from uuid import uuid4

import pycountry
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, PositiveInt, StringConstraints
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from editor import imported, redistribute, signature
from storage import EditorStream, engine
from tracker import DemoAPI, KeitaroAPI

app = FastAPI(title="Keitaro Wrapper")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
static = Path(__file__).with_name("static")
app.mount("/static", StaticFiles(directory=static), name="static")
mode = os.getenv("TRACKER_MODE", "demo")
if mode not in ("demo", "live"):
    raise RuntimeError("TRACKER_MODE должен быть demo или live")
tracker = KeitaroAPI() if mode == "live" else None
lock = Lock()


@app.middleware("http")
async def reject_cross_origin_writes(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse(status_code=403, content={"detail": "Недопустимый источник запроса"})
    return await call_next(request)

def work():
    # A single app process serializes local writes and comparisons with Keitaro.
    with lock, Session(engine) as db:
        yield db, (tracker or DemoAPI(db))


Work = Annotated[tuple, Depends(work)]


class CampaignInput(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
    country: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{2}$")]
    offer_id: PositiveInt
    domain_id: PositiveInt
    group_id: PositiveInt
    traffic_source_id: PositiveInt


class Change(BaseModel):
    action: Literal["add", "remove", "restore", "pin"]
    offer_id: PositiveInt


@app.get("/", include_in_schema=False)
def page():
    return FileResponse(static / "index.html")


def list_rows(api, path):
    return [row for row in api.request("GET", path) if row.get("state") != "deleted"]


def require_id(api, path, identifier):
    if not any(row["id"] == identifier for row in list_rows(api, path)):
        raise HTTPException(422, f"ID {identifier} не найден ({path})")


@app.get("/api/options")
def options(work: Work):
    db, api = work
    result = {"mode": mode}
    for key in ("domains", "groups", "traffic_sources", "offers", "campaigns"):
        result[key] = [
            {"id": row["id"], "name": row.get("name") or row.get("domain") or str(row["id"])}
            for row in list_rows(api, f"/{key}")
            if key != "groups" or row.get("type") in (None, "campaigns")
        ]
    db.commit()
    return result


@app.post("/api/campaigns", status_code=201)
def create(form: CampaignInput, work: Work):
    db, api = work
    if pycountry.countries.get(alpha_2=form.country) is None:
        raise HTTPException(422, "Укажите код страны ISO 3166-1 alpha-2")
    for path, identifier in (
        ("/domains", form.domain_id), ("/groups", form.group_id),
        ("/traffic_sources", form.traffic_source_id), ("/offers", form.offer_id),
    ):
        require_id(api, path, identifier)
    campaign = api.request("POST", "/campaigns", {
        "name": form.name, "alias": f"campaign-{uuid4().hex[:12]}",
        "type": "position", "state": "disabled", "domain_id": form.domain_id,
        "group_id": str(form.group_id), "traffic_source_id": form.traffic_source_id,
    })
    identifier = campaign["id"]
    common = {"campaign_id": identifier, "state": "active", "collect_clicks": True}
    try:
        api.request("POST", "/streams", {
            **common, "name": f"{form.country} → Google", "position": 1,
            "type": "regular", "schema": "redirect", "action_type": "http",
            "action_payload": "https://www.google.com/",
            "filters": [{"name": "country", "mode": "accept", "payload": [form.country]}],
        })
        api.request("POST", "/streams", {
            **common, "name": "Офферы", "position": 2,
            "type": "default", "schema": "landings", "action_type": "http",
            "offers": [{"offer_id": form.offer_id, "share": 100, "state": "active"}],
        })
        campaign = api.request("PUT", f"/campaigns/{identifier}", {"state": "active"})
    except HTTPException as error:
        if mode == "live":
            raise HTTPException(502, f"Проверьте кампанию #{identifier} в Keitaro. {error.detail}") from error
        raise
    db.commit()
    return {"id": identifier, "name": campaign.get("name", form.name)}


def sync_stream(db, campaign_id, remote):
    stream_id = remote["id"]
    offers = remote.get("offers") or []
    row = db.get(EditorStream, stream_id)
    if row is None:
        rows = imported(offers)
        row = EditorStream(stream_id=stream_id, campaign_id=campaign_id, draft=rows,
                           published=rows, remote_signature=signature(offers))
        db.add(row)
    elif row.draft == row.published:
        rows = imported(offers, row.published)
        row.draft = row.published = rows
        row.remote_signature = signature(offers)
    return row


def view(row, remote, names):
    return {
        "id": row.stream_id, "name": remote["name"],
        "editable": remote.get("schema") == "landings",
        "dirty": row.draft != row.published,
        "conflict": row.draft != row.published and
                    row.remote_signature != signature(remote.get("offers") or []),
        "offers": [dict(o, name=names.get(o["offer_id"], f"Оффер #{o['offer_id']}"))
                   for o in row.draft],
    }


@app.get("/api/campaigns/{campaign_id}/streams")
def fetch(campaign_id: PositiveInt, work: Work):
    db, api = work
    names = {o["id"]: o["name"] for o in list_rows(api, "/offers")}
    remotes = list_rows(api, f"/campaigns/{campaign_id}/streams")
    remotes.sort(key=lambda item: (item.get("position") or 0, item["id"]))
    result = [view(sync_stream(db, campaign_id, r), r, names) for r in remotes]
    db.commit()
    return result


def open_stream(work, stream_id):
    db, api = work
    remote = api.request("GET", f"/streams/{stream_id}")
    if remote.get("schema") != "landings" or remote.get("state") == "deleted":
        raise HTTPException(409, "Этот поток не редактируется")
    return sync_stream(db, remote["campaign_id"], remote), remote


@app.post("/api/streams/{stream_id}/draft")
def edit(stream_id: PositiveInt, change: Change, work: Work):
    db, api = work
    row, _ = open_stream(work, stream_id)
    offers = [dict(o) for o in row.draft]
    offer = next((o for o in offers if o["offer_id"] == change.offer_id), None)
    if change.action == "add":
        if offer:
            raise HTTPException(409, "Оффер уже есть в потоке или в архиве")
        require_id(api, "/offers", change.offer_id)
        offers.append(dict(offer_id=change.offer_id, state="active",
                           share=0, pinned=False, removed=False))
    elif offer is None:
        raise HTTPException(404, "Оффер отсутствует в потоке")
    elif change.action == "restore":
        if not offer["removed"]:
            raise HTTPException(409, "Оффер уже в потоке")
        require_id(api, "/offers", change.offer_id)
        offer.update(removed=False, state="active")
    elif change.action == "remove":
        if offer["removed"]:
            raise HTTPException(409, "Оффер уже удалён")
        if any(o["offer_id"] == change.offer_id for o in row.published):
            offer.update(removed=True, pinned=False, share=0)
        else:
            offers.remove(offer)
    else:
        if offer["removed"] or offer["state"] != "active":
            raise HTTPException(409, "Закрепить можно только активный оффер")
        offer["pinned"] = not offer["pinned"]
    row.draft = offers if change.action == "pin" else redistribute(offers)
    db.commit()
    return {"ok": True}


@app.post("/api/streams/{stream_id}/cancel")
def cancel(stream_id: PositiveInt, work: Work):
    db, _ = work
    row, remote = open_stream(work, stream_id)
    offers = remote.get("offers") or []
    row.draft = row.published = imported(offers, row.published)
    row.remote_signature = signature(offers)
    db.commit()
    return {"ok": True}


@app.post("/api/streams/{stream_id}/publish")
def publish(stream_id: PositiveInt, work: Work):
    db, api = work
    row, remote = open_stream(work, stream_id)
    if row.draft == row.published:
        return {"ok": True}
    current = remote.get("offers") or []
    payload = [{k: o[k] for k in ("offer_id", "share", "state")}
               for o in row.draft if not o["removed"]]
    before, after = signature(current), signature(payload)
    if before != row.remote_signature and before != after:
        raise HTTPException(409, "Офферы изменили в Keitaro. Отмените черновик и повторите правку.")
    if before != after:
        api.request("PUT", f"/streams/{stream_id}", {"offers": payload})
        remote = api.request("GET", f"/streams/{stream_id}")
        current = remote.get("offers") or []
        if signature(current) != after:
            raise HTTPException(502, "Keitaro сохранил другой набор офферов или долей. Проверьте поток.")
    row.draft = row.published = imported(current, row.draft)
    row.remote_signature = signature(current)
    db.commit()
    return {"ok": True}
