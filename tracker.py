import os

import httpx
from fastapi import HTTPException

from storage import DemoTracker

CATALOG = {
    "/domains": [{"id": 1, "name": "demo.example"}],
    "/groups": [{"id": 1, "name": "Демо", "type": "campaigns"}],
    "/traffic_sources": [{"id": 1, "name": "Демо-источник"}],
    "/offers": [{"id": i, "name": f"Демо-оффер {i}"} for i in range(101, 107)],
}


class DemoAPI:
    def __init__(self, db):
        self.db = db

    def request(self, method, path, payload=None):
        record = self.db.get(DemoTracker, 1)
        if record is None:
            record = DemoTracker(id=1, data={"campaigns": {}, "streams": {}, "next_id": 1})
            self.db.add(record)
            self.db.flush()

        data = record.data
        parts = path.strip("/").split("/")
        collection = parts[0]
        if method == "GET":
            if path in CATALOG:
                return CATALOG[path]
            if len(parts) == 3:
                self.request("GET", f"/campaigns/{parts[1]}")
                return [row for row in data["streams"].values()
                        if row["campaign_id"] == int(parts[1])]
            if collection in ("campaigns", "streams"):
                rows = data[collection]
                if len(parts) == 1:
                    return list(rows.values())
                if parts[1] in rows:
                    return rows[parts[1]]
            raise HTTPException(404, "Объект не найден")

        rows = data[collection].copy()
        if method == "POST":
            identifier = data["next_id"]
            data = {**data, "next_id": identifier + 1}
            rows[str(identifier)] = {"id": identifier, **payload}
        else:
            identifier = int(parts[1])
            if str(identifier) not in rows:
                raise HTTPException(404, "Объект не найден")
            rows[str(identifier)] = {**rows[str(identifier)], **payload}
        record.data = {**data, collection: rows}
        return rows[str(identifier)]


class KeitaroAPI:
    def __init__(self):
        url = os.environ["KEITARO_URL"].rstrip("/")
        if not url.endswith("/admin_api/v1"):
            url += "/admin_api/v1"
        self.client = httpx.Client(base_url=url, timeout=12,
                                   headers={"Api-Key": os.environ["KEITARO_API_KEY"]})

    def request(self, method, path, payload=None):
        try:
            params = {"type": "campaigns"} if method == "GET" and path == "/groups" else None
            response = self.client.request(method, path, json=payload, params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            raise HTTPException(404 if status == 404 else 502,
                                f"Keitaro вернул HTTP {status} ({method} {path})") from error
        except (httpx.RequestError, ValueError) as error:
            raise HTTPException(502, f"Не получен ответ Keitaro ({method} {path})") from error
