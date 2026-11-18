from fastapi import HTTPException


def signature(offers):
    return sorted([[o["offer_id"], o["share"], o.get("state", "active")] for o in offers])


def imported(offers, previous=()):
    catalog = {o["offer_id"]: dict(o) for o in previous}
    current = {o["offer_id"] for o in offers}
    for identifier, row in catalog.items():
        if identifier not in current:
            row.update(removed=True, pinned=False, share=0)
    for offer in offers:
        identifier = offer["offer_id"]
        pinned = catalog.get(identifier, {}).get("pinned", False)
        catalog[identifier] = dict(offer_id=identifier, share=offer["share"],
                                  state=offer.get("state", "active"), pinned=pinned, removed=False)
    return list(catalog.values())


def redistribute(rows):
    pinned = [o for o in rows if o["pinned"] and not o["removed"] and o["state"] == "active"]
    free = sorted((o for o in rows if not o["pinned"] and not o["removed"]
                   and o["state"] == "active"), key=lambda row: row["offer_id"])
    remaining = 100 - sum(o["share"] for o in pinned)
    if remaining < 0 or (pinned and not free and remaining != 0):
        raise HTTPException(409, "Открепите долю одного из офферов для пересчёта")
    if free:
        if remaining < len(free):
            raise HTTPException(409, "Недостаточно свободной доли для активных офферов")
        share, extra = divmod(remaining, len(free))
        for index, row in enumerate(free):
            row["share"] = share + int(index < extra)
    for row in rows:
        if row["removed"]:
            row.update(share=0, pinned=False)
    return rows
