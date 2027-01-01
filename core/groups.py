"""What groups of people are for, and which role a group for access gives.

User to group, group to role: nobody gets a role directly. A group for access always follows a group at the
connected access provider. Its members are never chosen here, so linking a sign-in to a person cannot give a right.
The group fields of the sign-in app stay valid beside these groups. They keep an administrator in."""
import os
import logging

from fastapi import HTTPException
from core.rights import manager

log = logging.getLogger("rooksaga.groups")
PURPOSES = {
    "access": dict(label="Access",text="Gives its members a role."),
    "support": dict(label="Support",text="Helps when something fails."),
    "ownership": dict(label="Ownership",text="Answers for a service or a CI, and sees what it costs."),
    "knowledge": dict(label="Knowledge",text="Keeps articles correct. Can be chosen as steward."),
    "approval": dict(label="Approval",text="Decides about suggested changes."),
    "audience": dict(label="Audience",text="Guests. They read the libraries that are open to them, and nothing else."),
    "lessons": dict(label="Rooksaga library",text="May write an own version of a lesson that comes with Rooksaga. With nobody in it, that library is read only."),
    "people": dict(label="Users and groups",text="May add and change people and ordinary groups, and connect sign-ins to people. Never gives a role."),
    "team": dict(label="Team",text="People who belong together, without a duty."),
}
# These already decide something. The others are noted until a function uses them.
USED = ("access","ownership","knowledge","audience","lessons","people")
# Being in one of these gives a right. Only an administrator changes such a group, or the people in it.
RIGHTS = {"access","audience","lessons","people"}
# The access provider decides who is in these.
FROM_PROVIDER = {"access","audience"}
# Every organization starts with these. They are empty, so they give nobody anything until somebody fills them.
# They are saved with their first change and can be renamed or deactivated like any other group.
READY = {f"00000000-0000-4000-8000-0000000001{n:02}":dict(name=name,purposes=[purpose],level=level) for n,(name,purpose,level) in enumerate((
    ("First-level support","support",1),("Knowledge keepers","knowledge",None),("Service owners","ownership",None),("Rooksaga library editors","lessons",None)),1)}
HIGHEST = ("administrator","editor","reviewer","reader","guest")
# What api.py brings: (connect, tenant, account, groups) is told after a sign-in was decided. It gives no right.
DECIDED = []


def ready_made(entries):
    taken = {e["name"].casefold() for e in entries.values() if e["kind"] == "group"}
    return {k:dict(g,id=k,revision=0,kind="group",members=[],active=True,role=None,external="") for k,g in READY.items()
            if k not in entries and g["name"].casefold() not in taken}


def highest(roles):
    return next((r for r in HIGHEST if r in roles),None)


def access_groups(entries):
    return {k:e for k,e in entries.items() if e["kind"] == "group" and e["active"] and e["role"] and e["external"]}


def decide(db, tenant, claim, names):
    """Role, role from the sign-in app alone, and the groups for access that match this account."""
    from core.callers import groups as agent_groups
    from core.articles import directory
    from core.oidc_plugin import granted
    if not isinstance(claim,list) or not all(isinstance(name,str) for name in claim):
        return None, None, []
    base = granted(claim,names)
    # A group for agents always restricts, whatever else the account is in.
    if base == "agent" or any(g["active"] and g["external"] and g["external"] in claim for g in agent_groups(db,tenant).values()):
        return "agent", None, []
    mine = {k:e["role"] for k,e in access_groups(directory(db,tenant)).items() if e["external"] in claim}
    return highest({base,*mine.values()}), base, sorted(mine)


def latest_roles(db, tenant):
    return {r["account"]:r for r in db.execute("""SELECT DISTINCT ON (account) id,account,name,role,base,groups,recorded_at
        FROM account_role WHERE tenant=%s ORDER BY account,id DESC""",(tenant,))}


def remember(db, user, base, groups):
    from core.people import shown
    before, name = latest_roles(db,user.tenant).get(user.subject), shown(user.display_name)
    if not before or (before["name"],before["role"],before["base"],sorted(map(str,before["groups"]))) != (name,user.role,base,groups):
        db.execute("INSERT INTO account_role(tenant,account,name,role,base,groups) VALUES (%s,%s,%s,%s,%s,%s::uuid[])",
                   (user.tenant,user.subject,name,user.role,base,groups))


def through(db, user):
    """Names of the groups that gave this account its role."""
    from core.articles import directory
    row, entries = latest_roles(db,user.tenant).get(user.subject), directory(db,user.tenant)
    if not row or row["role"] != user.role:
        return []
    return [entries[str(g)]["name"] for g in row["groups"] if entries.get(str(g),{}).get("role") == user.role]


def may_be_steward(entry):
    # A group without a purpose is older than purposes and stays valid until somebody chooses.
    return entry["kind"] == "user" or not entry["purposes"] or "knowledge" in entry["purposes"]


def sign_in_groups():
    """Role to provider group from the sign-in app, or None without a provider."""
    from core.oidc_plugin import current, role_groups
    return role_groups(current()) if os.getenv("AUTH_PLUGIN","basic") == "oidc" else None


def decided(connect, tenant, account, claim):
    """Tells others that somebody signed in, and with which groups. An error there never keeps anybody out."""
    for tell in DECIDED:
        try:
            tell(connect,tenant,account,claim)
        except Exception as exc:
            log.warning("What follows a sign-in was not kept: %s",type(exc).__name__)


def check(db, user, entry, previous, entries):
    """Fills in what an older client left out, and refuses what would be unsafe. Returns the four values to save."""
    old = previous or dict(purposes=[],level=None,role=None,external="")
    given = entry.model_fields_set
    purposes = list(entry.purposes) if "purposes" in given else list(old["purposes"])
    level = entry.level if "level" in given else old["level"]
    granted = entry.role if "role" in given else old["role"]
    external = (entry.external if "external" in given else old["external"]).strip()
    # Values that belonged to a purpose go with it.
    if "level" not in given and "support" not in purposes:
        level = None
    outside = FROM_PROVIDER & set(purposes)
    if "audience" in purposes:
        granted = "guest"
    elif granted == "guest":
        granted = granted if "role" in given and "access" in purposes else None
    if not outside:
        granted, external = (granted if "role" in given else None), (external if "external" in given else "")
    if entry.kind == "user":
        if purposes or level or granted or external:
            raise HTTPException(422,"Only groups have a purpose.")
        return [], None, None, ""
    if len(set(purposes)) != len(purposes) or any(p not in PURPOSES for p in purposes):
        raise HTTPException(422,"Choose from the listed purposes.")
    if previous and previous["purposes"] and not purposes:
        raise HTTPException(422,"Choose what the group is for.")
    if level and "support" not in purposes:
        raise HTTPException(422,"Only a group for support has a level.")
    if (outside or old["role"] or "people" in {*purposes,*old["purposes"]}) and not manager(user):
        raise HTTPException(403,"Administrator required")
    if not outside:
        if granted or external:
            raise HTTPException(422,"Only a group for access has a role and a group at the provider.")
    else:
        if len(purposes) != 1:
            raise HTTPException(422,"A group for access is for nothing else. Use a second group for the other purposes." if "access" in purposes else
                                "A group for an audience is for nothing else. Use a second group for the other purposes.")
        if "access" in purposes and granted == "guest":
            raise HTTPException(422,"For guests, choose Audience.")
        if entry.members:
            raise HTTPException(422,"The access provider decides who is in a group for access.")
        if not granted or not external:
            raise HTTPException(422,"Enter the group at the access provider." if "audience" in purposes else "Choose the role and enter the group at the access provider.")
        settings = sign_in_groups()
        if entry.active:
            from core.callers import groups as agent_groups
            if settings is None:
                raise HTTPException(409,"Connect an access provider for the web sign-in first.")
            if external in settings.values():
                raise HTTPException(422,"The sign-in app already uses this provider group.")
            if any(k != str(entry.id) and e["external"] == external for k,e in access_groups(entries).items()):
                raise HTTPException(422,"Another group already follows this provider group.")
            if any(g["active"] and g["external"] == external for g in agent_groups(db,user.tenant).values()):
                raise HTTPException(422,"This provider group is for agents. Use one of its own for people.")
    if previous and purposes and "knowledge" not in purposes and stewarded(db,user.tenant,previous["id"]):
        raise HTTPException(409,"This group looks after articles. Keep Knowledge, or choose another steward for them first.")
    if old["role"] == "administrator" and not (entry.active and granted == "administrator" and external == old["external"]):
        mine = latest_roles(db,user.tenant).get(user.subject)
        others = [entries[str(g)]["role"] for g in mine["groups"] if str(g) != str(entry.id) and str(g) in access_groups(entries)] if mine else []
        if mine and previous["id"] in mine["groups"] and "administrator" not in (mine["base"],*others):
            raise HTTPException(409,"You are administrator through this group. Ask another administrator, or get the role another way first.")
    return purposes, level, granted, external


def stewarded(db, tenant, key):
    from core.articles import scopes
    if any(s["steward"] == key for s in scopes(db,tenant).values()):
        return True
    return bool(db.execute("""SELECT 1 FROM (SELECT DISTINCT ON (article) steward,status FROM knowledge_revision
        WHERE tenant=%s ORDER BY article,revision DESC) a WHERE status<>'archived' AND steward=%s LIMIT 1""",(tenant,str(key))).fetchone())
