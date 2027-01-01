"""Which agents there are, in which group each one is, and what a caller may do. The list that the sign-in and the pages ask.

How an agent proves who it is stands in agents.py, and the assistants of people in personal.py."""
import os
from dataclasses import dataclass
from hashlib import sha256
from urllib.parse import urlsplit

from core.appstate import current, having
from core.rights import assistant

# The app that switches agent access on. Settings and records carry its id.
APP = next(iter(having("agents.read")))
PROFILES = {"guest": dict(label="Guest",text="Reads the articles that are open to chosen audiences. Nothing else."),
            "consult": dict(label="Read",text="Reads reviewed records and published articles. Changes nothing."),
            "maintain": dict(label="Propose",text="Also suggests changes. A person approves each one."),
            "personal": dict(label="Personal",text="Sees what its person sees. The one of an administrator or an editor also suggests changes, and the one of a reviewer about what this person looks after."),
            "operate": dict(label="Operate",text="Tests connected sources and can stop one. Changes no records.")}
# A role can be chosen as soon as it has tools of its own.
AVAILABLE = {"guest","consult","maintain","operate"}
# What a group can have on top. Off until an administrator gives it.
RIGHTS = {"logs": "Read the filtered log messages of machines"}
# Every organization starts with this group. It can be renamed or closed like any other.
STARTER = "00000000-0000-4000-8000-000000000001"


@dataclass(frozen=True)
class Caller:
    tenant: str
    key: str
    name: str
    way: str
    profile: str
    person: bool = False
    agent: str = ""
    # For a guest: the audiences it reads for.
    audience: tuple = ()
    # The sign-in of a person who connected an assistant.
    subject: str = ""
    # For the assistant of a person: their role at this moment, what it calls itself, and whether they left it reading only.
    role: str = ""
    program: str = ""
    limited: bool = False
    # The person left it to save what they accept in a talk.
    accepts: bool = False
    # A reviewer who looks after something. For exactly that, their assistant suggests (duties.Rights).
    duties: bool = False
    # For a machine agent: what its group has on top of the role.
    rights: tuple = ()

    @property
    def actor(self):
        """The name in a history."""
        return assistant(self.subject) if self.person else "agent:"+self.agent


def tenant():
    return os.getenv("APP_STORE_TENANT")


def switched_on(connect):
    """Settings of the app while it is enabled, or None."""
    if not tenant():
        return None
    with connect() as db:
        state = current(db,tenant(),APP)
    return state["settings"] if state["enabled"] else None


def digest(token):
    return sha256(token.encode()).hexdigest()


def active_agents(db, tenant):
    from core.shared_graph import latest, live, today
    day = today(db)
    return {r["id"]:r for r in latest(db,tenant).values() if r["type"] == "entity" and r["kind"] == "Agent" and live(r,day)}


def every_agent(db, tenant):
    """Also retired ones, for histories."""
    from core.shared_graph import latest
    return {r["id"]:r for r in latest(db,tenant).values() if r["type"] == "entity" and r["kind"] == "Agent"}


def groups(db, tenant):
    start = dict(revision=0,grp=STARTER,name="Read agents",profile="consult",external="",active=True,audience=[],rights=[])
    return {STARTER:start} | {str(r["grp"]):r for r in db.execute("""SELECT DISTINCT ON (grp) id AS revision,grp,name,profile,external,active,audience,rights
        FROM agent_group WHERE tenant=%s ORDER BY grp,id DESC""",(tenant,))}


def members(db, tenant):
    """Agent to group, for agents that are in one."""
    return {str(r["agent"]):str(r["grp"]) for r in db.execute("""SELECT DISTINCT ON (agent) agent,grp FROM agent_member
        WHERE tenant=%s ORDER BY agent,id DESC""",(tenant,)) if r["grp"]}


def accounts(db, tenant):
    return {r["account"]:r for r in db.execute("""SELECT DISTINCT ON (account) id AS revision,account,name,agent,actor,recorded_at
        FROM agent_account WHERE tenant=%s ORDER BY account,id DESC""",(tenant,))}


def allowed(db, tenant, agent):
    """The role of the agent's group, or None."""
    group = groups(db,tenant).get(members(db,tenant).get(str(agent)))
    return group["profile"] if group and group["active"] and group["profile"] in AVAILABLE else None


def matched(db, tenant, names):
    """The role from the provider's groups: that of the matching group here. In doubt the smaller one."""
    if not isinstance(names,list) or not all(isinstance(n,str) for n in names):
        return None
    found = {g["profile"] for g in groups(db,tenant).values() if g["active"] and g["external"] and g["external"] in names}
    return next((p for p in PROFILES if p in found and p in AVAILABLE),None)


def heard(db, tenant, agent, names=None):
    """The audiences of the agent's group. With groups of a provider only those that all of them share."""
    known = groups(db,tenant)
    if names:
        found = [set(g["audience"]) for g in known.values() if g["active"] and g["external"] and g["external"] in names and g["profile"] == "guest"]
        if found:
            return tuple(sorted(set.intersection(*found)))
    return tuple(known.get(members(db,tenant).get(str(agent)),{}).get("audience") or ())


def rights(db, tenant, agent, names=None):
    """What the agent's group has on top of its role. With groups of a provider only what all of them share."""
    known = groups(db,tenant)
    found = [g for g in known.values() if g["active"] and g["external"] and g["external"] in (names or ())]
    if not found:
        found = [g for g in [known.get(members(db,tenant).get(str(agent)))] if g and g["active"]]
    return tuple(sorted(set.intersection(*(set(g["rights"]) for g in found)))) if found else ()


def in_charge(db, tenant):
    """Agent to the people and groups that are responsible for it. Only those that are active count."""
    from core.articles import directory
    from core.shared_graph import latest, live, today
    records, entries, day, found = latest(db,tenant), directory(db,tenant), today(db), {}
    for r in records.values():
        if r["type"] == "relationship" and r["name"] == "supervises" and live(r,day):
            kind,_,key = r["source"].partition(":")
            who = records.get(key) if kind == "entity" else entries.get(key)
            if who and who["active"]:
                found.setdefault(r["target"].partition(":")[2],[]).append(dict(record=r["id"],source=r["source"],name=who["name"]))
    return found


def connected_provider():
    """Address of the provider people sign in with, or None. Agents may use this one only."""
    from core.oidc_plugin import current as sign_in
    return sign_in()["ISSUER"] if os.getenv("AUTH_PLUGIN","basic") == "oidc" else None


def same_provider(issuer):
    # Some providers have an address of their own for each application, all on one host.
    home = connected_provider()
    return bool(home and issuer) and urlsplit(issuer)[:2] == urlsplit(home)[:2]


def end_keys(db, tenant, account, by, name=None):
    return db.execute("""INSERT INTO personal_key_end(key,actor) SELECT k.id,%(by)s FROM personal_key k WHERE k.tenant=%(tenant)s AND k.account=%(account)s
        AND (%(name)s::text IS NULL OR k.program=%(name)s) AND NOT EXISTS (SELECT 1 FROM personal_key_end e WHERE e.key=k.id) ON CONFLICT DO NOTHING""",
        dict(by=by,tenant=tenant,account=account,name=name)).rowcount
