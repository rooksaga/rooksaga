"""Which person is signed in. A sign-in account is linked to a user record, and assignments use the record.

A new account gets its own user record. If a similar name already exists, nothing is linked until an
administrator confirms: anyone can choose a display name, and the link decides whose tasks they see.
An exception is an account that the access provider itself knows from before a move, see known_accounts.py.
A link never gives a role. Roles come from the sign-in, see groups.py. Two purposes of a group do give its members a
small right, so only an administrator connects a sign-in to such a person."""
import json
import os
import re
import unicodedata
from typing import Literal
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from core.rights import assistant, manager, Principal, role
# What api.py brings. KNOWN_BY: (db, tenant, account) gives the person of an account that was never here, or None.
# OUTSIDE: (db, tenant) gives the names of groups that the access provider has.
KNOWN_BY, OUTSIDE = [], []


def words(name):
    """Name parts to compare, without accents, case or an email domain."""
    text = unicodedata.normalize("NFKD", name.split("@")[0]).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return {w for w in re.split(r"[\W_]+", text) if w}


def shown(name):
    """The name kept for an account. An email address is not stored."""
    text = "".join(c for c in name.split("@")[0] if c.isprintable()).strip()[:120]
    return text or "Unnamed"


def same_word(a, b):
    """Two parts of a name that can mean the same: equal, shortened, or an initial."""
    return a == b or min(len(a),len(b)) != 2 and (a.startswith(b) or b.startswith(a))


def similar(name, entries):
    """User records this account could belong to. A hint for a person. Every part of the shorter name has to fit,
    because a shared last name alone says that two people are related, not that they are one."""
    mine = words(name)
    result = []
    for key,row in entries.items():
        other = words(row["name"])
        joined, theirs = "".join(sorted(mine)), "".join(sorted(other))
        short, long = sorted((mine,other),key=len)
        if row["kind"] == "user" and (joined == theirs or short and all(any(same_word(a,b) for b in long) for a in short)):
            result.append(key)
    return result


def links(db, tenant):
    """The latest row of each account. One that was chosen before the first sign-in and taken back is as if it never was."""
    return {row["account"]:row for row in db.execute("""SELECT DISTINCT ON (account) id,account,name,state,person,recorded_at,chosen
        FROM account_link WHERE tenant=%s ORDER BY account,id DESC""",(tenant,)).fetchall() if not (row["chosen"] and row["state"] == "unlinked")}


def write(db, tenant, account, name, state, person, actor, chosen=False):
    """chosen: an administrator named this account, and nobody has signed in with it yet."""
    db.execute("""INSERT INTO account_link(tenant,account,name,state,person,actor,chosen) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
               (tenant,account,name,state,person,actor,chosen))


def lock(db, tenant):
    # The same lock as a change to users and groups.
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),0)",(tenant,))


def person_of(db, user):
    """The user record of the signed-in account, or None. Waiting, unlinked and inactive count as nobody."""
    from core.articles import directory
    row = links(db,user.tenant).get(user.subject)
    entry = row and row["state"] == "linked" and directory(db,user.tenant).get(str(row["person"]))
    return entry if entry and entry["active"] else None


def person_now(db, tenant, account, name):
    """The person behind a key with their role of this moment, or None. With an access provider it is the role of the last sign-in."""
    from core.callers import accounts, connected_provider
    from core.articles import directory
    from core.groups import HIGHEST, latest_roles
    from core.shared_graph import alias
    if os.getenv("AUTH_PLUGIN","basic") == "oidc":
        row = latest_roles(db,tenant).get(account) if account.startswith(connected_provider()+"#") else None
    else:
        row = json.loads(os.getenv("ACCOUNTS") or "{}").get(account)
        row = row if row and row.get("tenant") == tenant else None
    user = Principal(tenant,account,name,row and row.get("role"))
    if role(user) not in HIGHEST or alias(user) is not None or accounts(db,tenant).get(account,{}).get("agent"):
        return None
    link = links(db,tenant).get(account)
    entry = link and link["state"] == "linked" and directory(db,tenant).get(str(link["person"]))
    return None if entry and not entry["active"] else Principal(tenant,account,name,role(user))


def keeper(db, user):
    """May manage people and ordinary groups. An administrator always may, others through a group with that purpose."""
    from core.articles import directory
    if manager(user):
        return True
    me = person_of(db,user) if user.role in ("reader","reviewer","editor") else None
    return bool(me) and any(g["active"] and "people" in g["purposes"] and me["id"] in g["members"] for g in directory(db,user.tenant).values())


def administers(db, tenant, account):
    """Whether this sign-in is one of an administrator, as far as anybody can know before the next sign-in."""
    from core.groups import latest_roles
    mode = os.getenv("AUTH_PLUGIN","basic")
    if tenant == os.getenv("APP_STORE_TENANT") and mode+":"+account == os.getenv("APP_STORE_ADMIN"):
        return True
    if mode == "basic":
        known = json.loads(os.getenv("ACCOUNTS") or "{}").get(account,{})
        return known.get("tenant") == tenant and known.get("role") == "administrator"
    return latest_roles(db,tenant).get(account,{}).get("role") == "administrator"


def protected(db, tenant):
    """People whose record only an administrator changes: administrators, members of a group that gives a right, and owners, who see prices.
    Otherwise somebody could connect their own sign-in to such a person."""
    from core.articles import directory
    from core.groups import RIGHTS
    from core.duties import holding
    from core.responsible import members
    entries = directory(db,tenant)
    return {m for p in holding(db,tenant) for m in members(entries,p)} | {str(r["person"]) for r in links(db,tenant).values() if r["state"] == "linked" and administers(db,tenant,r["account"])} | {
        str(m) for g in directory(db,tenant).values() if g["active"] and RIGHTS & set(g["purposes"]) for m in g["members"]}


def may_change(db, user, entry):
    """Refuses a change to users and groups that this person may not make. The caller saves in the same transaction."""
    from core.articles import directory
    from core.duties import holding
    from core.groups import RIGHTS, ready_made
    if manager(user):
        return
    lock(db,user.tenant)
    if not keeper(db,user):
        raise HTTPException(403,"Article administrator required")
    entries = directory(db,user.tenant)
    old = (entries | ready_made(entries)).get(str(entry.id),{})
    if (str(entry.id) in protected(db,user.tenant) | holding(db,user.tenant) or old.get("role") or entry.role or entry.external.strip()
            or RIGHTS & {*old.get("purposes",()),*entry.purposes}):
        raise HTTPException(403,"This gives somebody a right, or belongs to somebody who has one. Ask an administrator.")


def recognised(db, tenant, account):
    """The person of an account that is new here, if somebody knows it, or None."""
    return next((person for ask in KNOWN_BY if (person := ask(db,tenant,account))),None)


def arrive(connect, user, granted):
    """Called when a person opens the application. Records the account once."""
    from core.articles import Entry, directory, edit_entry
    from core.shared_graph import alias
    if granted in (None,"agent") or alias(user):
        return None
    with connect() as db:
        row = links(db,user.tenant).get(user.subject)
        if not row or row["chosen"]:
            lock(db,user.tenant)
            row = links(db,user.tenant).get(user.subject)
            if row and row["chosen"]:
                # The first sign-in of an account that was chosen before.
                write(db,user.tenant,user.subject,shown(user.display_name),"linked",row["person"],user.subject)
        entries = directory(db,user.tenant)
        if not row:
            name = shown(user.display_name)
            if (person := recognised(db,user.tenant,user.subject)) in entries:
                write(db,user.tenant,user.subject,name,"linked",person,user.subject)
            elif similar(name,entries):
                write(db,user.tenant,user.subject,name,"waiting",None,user.subject)
            else:
                made = edit_entry(db,user,Entry(kind="user",name=name))
                write(db,user.tenant,user.subject,name,"linked",made["id"],user.subject)
                entries = directory(db,user.tenant)
            row = links(db,user.tenant)[user.subject]
        entry = entries.get(str(row["person"]))
        if row["state"] != "linked":
            return dict(state=row["state"],id=None,name=None)
        return dict(state="linked" if entry["active"] else "inactive",id=entry["id"],name=entry["name"])


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str = Field(min_length=1,max_length=1000)
    revision: int = Field(gt=0)
    action: Literal["link","new","unlink"]
    person: UUID | None = None
    name: str = Field(default="",max_length=120)


def register_people(app, identity, connect):
    from core.articles import Entry, directory, edit_entry
    from core.assign import keep_fallback

    def administrator(user=Depends(identity)):
        with connect() as db:
            if not keeper(db,user):
                raise HTTPException(403,"Your role can read. Ask the administrator for the reviewer role." if user.role == "reader" else "Administrator required")
        return user

    @app.get("/people.js")
    def script(user=Depends(identity)):
        return FileResponse("people.js",media_type="text/javascript")

    @app.get("/people/names")
    def names(user=Depends(identity)):
        """How each account is called today. Histories store the account, so a new name shows everywhere."""
        from core.callers import every_agent
        from core.articles import directory
        with connect() as db:
            entries = directory(db,user.tenant)
            said = {key:entries[str(row["person"])]["name"] if row["state"] == "linked" and str(row["person"]) in entries else row["name"]
                    for key,row in links(db,user.tenant).items()}
            return said | {assistant(key):name+", through an assistant" for key,name in said.items()} | {"agent:"+key:a["name"] for key,a in every_agent(db,user.tenant).items()}

    @app.get("/people/accounts")
    def accounts(user=Depends(administrator)):
        with connect() as db:
            entries = directory(db,user.tenant)
            kept = protected(db,user.tenant)
            return [dict(row,you=row["account"]==user.subject,locked=not manager(user) and (str(row["person"]) in kept or administers(db,user.tenant,row["account"])),
                         similar=similar(row["name"],entries) if row["state"]!="linked" else [])
                    for row in sorted(links(db,user.tenant).values(),key=lambda r:(r["name"].casefold(),r["id"]))]

    @app.get("/people/access")
    def access(user=Depends(administrator)):
        """Which role each account got at its latest sign-in, and why."""
        from core.groups import PURPOSES, RIGHTS, USED, latest_roles, sign_in_groups
        with connect() as db:
            rows = sorted(latest_roles(db,user.tenant).values(),key=lambda r:(r["name"].casefold(),r["id"]))
            kept = sorted(protected(db,user.tenant))
            outside = sorted({name for give in OUTSIDE for name in give(db,user.tenant)},key=str.casefold) if manager(user) else []
        if not manager(user):
            return dict(purposes={k:dict(p,used=k in USED) for k,p in PURPOSES.items() if k not in RIGHTS},settings=None,accounts=[],locked=kept,rights=sorted(RIGHTS))
        return dict(locked=[],rights=[],outside=outside,purposes={k:dict(p,used=k in USED) for k,p in PURPOSES.items()},settings=sign_in_groups(),
                    accounts=[dict(r,you=r["account"]==user.subject) for r in rows])

    @app.post("/people/accounts")
    def link(c:Link,user=Depends(administrator)):
        with connect() as db:
            lock(db,user.tenant)
            row = links(db,user.tenant).get(c.account)
            if not row or row["id"] != c.revision:
                raise HTTPException(409,"This sign-in changed. Reload before deciding.")
            if not manager(user) and (administers(db,user.tenant,c.account) or {str(row["person"]),str(c.person)} & protected(db,user.tenant)):
                raise HTTPException(403,"This gives somebody a right, or belongs to somebody who has one. Ask an administrator.")
            if c.action == "unlink":
                if row["state"] != "linked":
                    raise HTTPException(422,"This sign-in is not linked.")
                write(db,user.tenant,c.account,row["name"],"unlinked",None,user.subject,chosen=row["chosen"])
                keep_fallback(db,user.tenant)
                return {"state":"unlinked"}
            if row["state"] == "linked":
                raise HTTPException(422,"Undo the current link first.")
            if c.action == "new":
                person = edit_entry(db,user,Entry(kind="user",name=c.name.strip() or row["name"]))["id"]
            else:
                entry = directory(db,user.tenant).get(str(c.person))
                if not entry or entry["kind"] != "user" or not entry["active"]:
                    raise HTTPException(422,"Choose an active user.")
                person = entry["id"]
            write(db,user.tenant,c.account,row["name"],"linked",person,user.subject)
            return {"state":"linked","person":person}


def chosen(db, tenant, person):
    row = db.execute("SELECT choices FROM person_setting WHERE tenant=%s AND person=%s ORDER BY id DESC LIMIT 1",(tenant,person)).fetchone()
    return row["choices"] if row else None


def preferences(connect, user):
    """For the first answer of the application. None without a user record or before the first choice."""
    with connect() as db:
        me = person_of(db,user)
        return chosen(db,user.tenant,me["id"]) if me else None
