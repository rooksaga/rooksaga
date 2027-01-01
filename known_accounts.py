"""The accounts that the access provider lists, so that a person is connected before the first sign-in.

An administrator switches this on in the app of the provider. Only the key, the display name and whether the account is
on are kept, and only the last answer. A chosen key says who somebody is. What they may do still comes from the sign-in."""
from datetime import datetime, timedelta, timezone
import logging
import os
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core import people
from apps.saved import Told
from core.appstate import REGISTRY, current, having
from core.articles import directory
from core.duties import held
from core.rights import full
from signins import door

log = logging.getLogger("rooksaga.accounts")
FRESH, AGAIN = timedelta(hours=23), timedelta(hours=3)
# When each connection was asked last. After a restart it is asked again.
ASKED = {}


def sources():
    """Apps that can name accounts. Each says so in its manifest."""
    return having("accounts.read")


def wanted(db, tenant):
    """App and connection to its settings, where an administrator allowed it."""
    return [(k,a,n,c) for k,a in sources().items() if (now := current(db,tenant,k))["enabled"] and now["settings"].get("accounts")
            for n,c in a.connections().items() if not c.get("paused")]


def keep(db, tenant, source, connection, at, found, problem):
    """A failure keeps the answer before it, unless that came from another address."""
    db.execute("""INSERT INTO known_account AS k (tenant,source,connection,door,people,problem) VALUES (%s,%s,%s,%s,%s,%s)
        ON CONFLICT (tenant,source,connection) DO UPDATE SET problem=excluded.problem,door=excluded.door,
            people=CASE WHEN excluded.problem='' OR k.door<>excluded.door THEN excluded.people ELSE k.people END,
            recorded_at=CASE WHEN excluded.problem='' THEN now() ELSE k.recorded_at END""",(tenant,source,connection,at,Jsonb(found),problem))


def ask(asked, place, settings, read, force=False):
    """What an app answers, and the reason if it does not. None if it is too early to ask again. asked: when each connection was asked last."""
    now, place = datetime.now(timezone.utc), (*place,settings["endpoint"])
    at, failed = asked.get(place,(None,False))
    if at and not force and now-at < (AGAIN if failed else FRESH):
        return None
    found, problem = [], ""
    try:
        found = read(settings)
    except Told as exc:
        problem = str(exc)
    except (httpx.HTTPError,OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError) as exc:
        # Only the kind of failure. A message can repeat an address.
        log.warning("%s not read: %s",place[1],type(exc).__name__)
        problem = "It did not answer."
    asked[place] = now, bool(problem)
    return found, problem


def refresh(connect, tenant, force=False):
    with connect() as db:
        due = wanted(db,tenant)
    for key,app,name,settings in due:
        # An address is not kept, not even if somebody uses it as the name.
        read = lambda s:sorted((dict(key=a["key"],name=people.shown(a["name"]),active=a["active"]) for a in app.accounts(s)),key=lambda a:(a["name"].casefold(),a["key"]))
        if answer := ask(ASKED,(tenant,key,name),settings,read,force):
            with connect() as db:
                keep(db,tenant,key,name,door(settings),*answer)


def tick(connect):
    if tenant := os.getenv("APP_STORE_TENANT"):
        refresh(connect,tenant)


def home():
    from core.callers import connected_provider
    return connected_provider()


def earlier(db, tenant, issuer):
    """Key to the people who signed in with it before, at another address of the same access provider. Such an address belongs to
    one installation, so it is a new one after a move, while the key of a person stays."""
    found = {}
    for account,r in people.links(db,tenant).items():
        at, _, key = account.partition("#")
        if key and at != issuer and urlsplit(at)[:2] == urlsplit(issuer)[:2] and r["state"] == "linked":
            found.setdefault(key,set()).add(str(r["person"]))
    return found


def recognised(db, tenant, account):
    """The person of an account that is new here, or None. The provider itself has to list the key, and it may lead to one person only."""
    issuer, _, key = account.partition("#")
    who = earlier(db,tenant,issuer).get(key,()) if home() and issuer == home() else ()
    if len(who) != 1:
        return None
    said = known(db,tenant)
    on = not said["problem"] and any(a["key"] == key and a["active"] for a in said["accounts"])
    return next(iter(who)) if on else None


def known(db, tenant):
    """What the page needs: the accounts, and whether they are those that sign in here."""
    on, rows = wanted(db,tenant), {}
    result = dict(provider=bool(home()),on=bool(on),problem="",hint="",at=None,fits=False,accounts=[])
    if not on or not home():
        return result
    for key,app,name,settings in on:
        row = db.execute("SELECT door,people,problem,recorded_at FROM known_account WHERE tenant=%s AND source=%s AND connection=%s",(tenant,key,name)).fetchone()
        if row and row["door"] == door(settings):
            result.update(problem=result["problem"] or row["problem"],at=row["recorded_at"],hint=app.manifest.get("accounts",{}).get("differs",""))
            rows |= {a["key"]:a for a in row["people"]}
    linked = {r["account"][len(home())+1:]:r for r in people.links(db,tenant).values() if r["account"].startswith(home()+"#")}
    # A provider can name people by another key in the sign-in than in its list. Then every choice would be wrong.
    before = {k:next(iter(who)) for k,who in earlier(db,tenant,home()).items() if len(who) == 1 and k not in linked}
    result["fits"] = any(k in rows and not r["chosen"] for k,r in linked.items()) or any(k in rows for k in before)
    if result["fits"]:
        result["accounts"] = [dict(a,person=str(r["person"]) if (r := linked.get(k)) and r["state"] == "linked" else before.get(k)) for k,a in rows.items()]
    return result


def away(db, tenant):
    """People none of whose accounts at the provider can sign in any more, each with whether it is only switched off. It says nothing while the list is in doubt."""
    said = known(db,tenant)
    if said["problem"] or not said["fits"]:
        return {}
    on, found = {a["key"]:a["active"] for a in said["accounts"]}, {}
    for account,r in people.links(db,tenant).items():
        key = account.removeprefix(home()+"#")
        # An account that was only chosen can be missing for another reason, such as a mistyped key.
        if key != account and r["state"] == "linked" and not (r["chosen"] and key not in on):
            found.setdefault(str(r["person"]),[]).append(on.get(key))
    return {p:"off" if False in all_ else "gone" for p,all_ in found.items() if not any(all_)}


def waiting(db, tenant, state):
    """One task for each person here whose account is gone, with how much still names them."""
    if not (left := away(db,tenant)):
        return
    entries, much = directory(db,tenant), held(db,tenant)
    for person,how in left.items():
        if entries.get(person,{}).get("active"):
            n = much[person]
            yield dict(key="away:"+person,version=how,title=entries[person]["name"],why="Only an administrator decides about users",weight=n,page="People",administrators=True,full=True,stays=True,
                       ask=f"The account at the access provider {'is switched off' if how == 'off' else 'is not there any more'}. Nothing was changed here. "+
                       (f"{'One thing' if n == 1 else f'{n} things'} here still {'has' if n == 1 else 'have'} this person as responsible. Choose somebody else first, then make the user inactive." if n else "If this person has left, make the user inactive here too."))


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    on: bool
    revision: int = Field(ge=0)


def chosen(db, user, key, what, c):
    """An administrator allows an app to read one thing more, or takes it back. what: the name of this choice in the manifest."""
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,key))
    state = current(db,user.tenant,key)
    if not state["installed"] or not REGISTRY[key].ready() or state["revision"] != c.revision:
        raise HTTPException(409,"Connect it first, or refresh the App Store.")
    db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings)
        VALUES (%s,%s,%s,%s,true,%s,%s)""",(user.tenant,key,user.subject,what,state["enabled"],Jsonb(state["settings"] | {what:c.on})))


class Ahead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    person: UUID
    key: str = Field(min_length=1,max_length=255,pattern=r"^[\x21-\x7e]+$")


def register_accounts(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not full(user):
            raise HTTPException(403,"Administrator required")
        return user

    def said(user):
        with connect() as db:
            return known(db,user.tenant)

    @app.get("/people/known")
    def show(user=Depends(administrator)):
        return said(user)

    @app.post("/people/known")
    def again(user=Depends(administrator)):
        refresh(connect,user.tenant,force=True)
        return said(user)

    @app.post("/people/ahead")
    def ahead(c: Ahead, user=Depends(administrator)):
        """Connects a person to an account that may never have signed in."""
        from core.callers import accounts
        if not home():
            raise HTTPException(422,"No access provider is connected. People sign in with a local account.")
        account = home()+"#"+c.key
        with connect() as db:
            people.lock(db,user.tenant)
            entries, row = directory(db,user.tenant), people.links(db,user.tenant).get(account)
            person = entries.get(str(c.person))
            if not person or person["kind"] != "user" or not person["active"]:
                raise HTTPException(422,"Choose an active user.")
            if row and row["state"] == "linked":
                raise HTTPException(409,f"This key already belongs to {entries[str(row['person'])]['name']}.")
            if accounts(db,user.tenant).get(account,{}).get("agent"):
                raise HTTPException(422,"This is the account of an assistant.")
            people.write(db,user.tenant,account,row["name"] if row else person["name"],"linked",person["id"],user.subject,chosen=not row)
        return {"state":"linked","person":person["id"]}

    for key in sources():
        def switch(c: Switch, key=key, user=Depends(administrator)):
            with connect() as db:
                chosen(db,user,key,"accounts",c)
                if not c.on:
                    db.execute("DELETE FROM known_account WHERE tenant=%s AND source=%s",(user.tenant,key))
            if not c.on:
                return {"message":"Saved. The list of accounts is deleted here. Everybody who is connected stays connected."}
            refresh(connect,user.tenant,force=True)
            now = said(user)
            if now["problem"]:
                return {"message":"Saved, but the list could not be read. "+now["problem"]}
            return {"message":f"Saved. {len(now['accounts'])} accounts can be chosen under Users and groups." if now["fits"] else "Saved. Open a person under Users and groups to see what is still missing."}
        app.post(f"/apps/{key}/accounts",name=f"accounts_{key}")(switch)
