"""The page of the person who is signed in: who they are here, why they have their role, and how they want to see things."""
import os
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import available_timezones

from fastapi import Depends, HTTPException, Request
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

import people
import sessions


class Choices(BaseModel):
    """Left out means unchanged."""
    model_config = ConfigDict(extra="forbid")
    measures: Literal["metric","inch"] | None = None
    temperature: Literal["C","F"] | None = None
    numbers: Literal["","en-US","de-DE"] | None = None
    dates: Literal["","en-GB","en-US","iso"] | None = None
    # Empty: the zone of the browser.
    zone: str | None = Field(default=None,max_length=64)
    look: Literal["","day","night"] | None = None
    overview: Literal["mine","everything","services"] | None = None
    start: Literal["","Today","Overview","My tasks","Inventory","Map","Knowledge"] | None = None

    @field_validator("zone")
    @classmethod
    def known(cls, zone):
        if zone and zone not in available_timezones():
            raise ValueError("Choose a time zone from the list.")
        return zone


def chosen(db, tenant, person):
    row = db.execute("SELECT choices FROM person_setting WHERE tenant=%s AND person=%s ORDER BY id DESC LIMIT 1",(tenant,person)).fetchone()
    return row["choices"] if row else None


def zone_of(connect, tenant, account):
    """The time zone somebody chose, or None."""
    with connect() as db:
        row = people.links(db,tenant).get(account)
        return ((chosen(db,tenant,row["person"]) if row and row["state"] == "linked" else None) or {}).get("zone")


def preferences(connect, user):
    """For the first answer of the application. None without a user record or before the first choice."""
    with connect() as db:
        me = people.person_of(db,user)
        return chosen(db,user.tenant,me["id"]) if me else None


def register_mypage(app, identity, connect):
    @app.get("/mypage.js")
    def script(user=Depends(identity)):
        return FileResponse("mypage.js",media_type="text/javascript")

    @app.get("/me")
    def show(request:Request,user=Depends(identity)):
        from articles import directory
        from entitled import own_groups
        from groups import latest_roles
        from tasks import members
        mode = os.getenv("AUTH_PLUGIN","basic")
        provider = mode == "oidc"
        with connect() as db:
            entries, me = directory(db,user.tenant), people.person_of(db,user)
            link = people.links(db,user.tenant).get(user.subject)
            mine = [e for e in entries.values() if me and e["kind"] == "group" and str(me["id"]) in members(entries,str(e["id"]))]
            role = latest_roles(db,user.tenant).get(user.subject)
            opens = own_groups(db,user.tenant,user.subject) if provider else []
            own = sessions.of_person(db,user,sessions.key_of(request)) if provider or mode == "local" else []
        host = None
        if provider:
            from oidc_plugin import current
            host = urlsplit(current()["ISSUER"]).hostname
        return dict(provider=host,local=mode == "local",account=user.display_name,since=link and link["recorded_at"],
                    person=me and dict(id=me["id"],name=me["name"]),
                    groups=sorted((dict(name=e["name"],purposes=e["purposes"]) for e in mine),key=lambda g:g["name"].casefold()),
                    access=[entries[str(g)]["name"] for g in role["groups"] if str(g) in entries] if role else [],
                    from_sign_in=bool(role and role["base"]),opens=opens,sessions=own)

    @app.post("/me/preferences")
    def save(c:Choices,user=Depends(identity)):
        """Only for the own record. It gives no right, so every role may do it."""
        with connect() as db:
            me = people.person_of(db,user)
            if not me:
                raise HTTPException(409,"Your sign-in is not connected to a user record yet. Until then this browser remembers your choice.")
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,"preferences:"+str(me["id"])))
            before = chosen(db,user.tenant,me["id"])
            now = (before or {}) | c.model_dump(exclude_none=True)
            if now != (before or {}):
                db.execute("INSERT INTO person_setting(tenant,person,choices,actor) VALUES (%s,%s,%s,%s)",(user.tenant,me["id"],Jsonb(now),user.subject))
        return now

    @app.post("/me/sessions/end")
    def end(request:Request,user=Depends(identity)):
        """Ends the own sessions in other browsers. This one stays."""
        with connect() as db:
            return {"ended":sessions.end_others(db,user,sessions.key_of(request))}
