"""Who may connect as an agent, and with which profile.

There are two ways in: a token given out here, or an access token from the access provider that is connected
as sign-in app, whichever it is. Both end in the same Caller, and only its profile decides.

There are two types, and the way of signing in decides which one it is. A machine agent has a record here and the
role of its group, never the rights of a person. A personal agent is the assistant of the person who signed in: it
sees what this person sees and suggests in their name, and the person can leave it less.

The provider decides who gets in. What an agent may do follows from its group here: agents are in groups, and
only groups have a role. An agent without a group has no access."""
import logging
import re
import secrets
import threading
import time
from datetime import timedelta
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core.rights import Principal
import personal
import ways
from core.appstate import current
from core.callers import (APP, AVAILABLE, PROFILES, RIGHTS, Caller, accounts, active_agents, allowed, connected_provider, digest, groups, heard,
                     in_charge, matched, members, rights, same_provider, tenant)
from core.oidc_plugin import origin
from core.rights import manager

log = logging.getLogger("rooksaga.agents")
PREFIX = "omn_"
# A provider token lives at most this long, so a removed group ends access within this time.
LONGEST = 3600
ALGORITHMS = ("RS256", "ES256")


def by_token(connect, token):
    with connect() as db:
        row = db.execute("""SELECT t.* FROM agent_token t WHERE key_hash=%s AND tenant=%s AND expires_at>now()
                            AND NOT EXISTS (SELECT 1 FROM agent_token_end e WHERE e.token=t.id)""",
                         (digest(token),tenant())).fetchone()
        agent = row and active_agents(db,row["tenant"]).get(str(row["agent"]))
        profile = agent and allowed(db,row["tenant"],row["agent"])
        audience = heard(db,row["tenant"],row["agent"]) if agent else ()
        more = rights(db,row["tenant"],row["agent"]) if agent else ()
    if not agent or not profile:
        return None
    return Caller(row["tenant"],f"token:{row['id']}",agent["name"]+" · "+row["device"],"token",profile,agent=agent["id"],audience=audience,rights=more)


class Keys:
    """Public keys of the provider. Unknown keys are looked up again, but at most once a minute."""
    def __init__(self):
        self.lock, self.issuer, self.keys, self.at = threading.Lock(), None, {}, 0

    def get(self, issuer, kid):
        with self.lock:
            now = time.monotonic()
            if issuer != self.issuer or now-self.at > 3600 or kid not in self.keys and now-self.at > 60:
                self.issuer, self.at, self.keys = issuer, now, read_keys(issuer)
            return self.keys.get(kid)


def read_keys(issuer):
    import jwt
    with httpx.Client(trust_env=False,follow_redirects=False,timeout=8) as client:
        meta = client.get(issuer.rstrip("/")+"/.well-known/openid-configuration").raise_for_status().json()
        if meta["issuer"] != issuer or not meta["jwks_uri"].startswith("https://"):
            raise ValueError("Unexpected issuer")
        found = client.get(meta["jwks_uri"]).raise_for_status().json()["keys"]
    return {k["kid"]:jwt.PyJWK(k).key for k in found if k.get("kid") and k.get("kty") in ("RSA","EC") and k.get("use","sig") == "sig"}


KEYS = Keys()


def by_provider(connect, token, settings):
    """The account of a machine agent at the provider. Assistants of people connect in Rooksaga (connecting.py)."""
    import jwt
    from core.groups import decide
    from core.oidc_plugin import current as sign_in, role_groups
    if not same_provider(settings.get("issuer")) or not settings.get("client_id"):
        return None
    head = jwt.get_unverified_header(token)
    if head.get("alg") not in ALGORITHMS or not isinstance(head.get("kid"),str):
        return None
    key = KEYS.get(settings["issuer"],head["kid"])
    if not key:
        return None
    claims = jwt.decode(token,key,algorithms=[head["alg"]],issuer=settings["issuer"],audience=settings["client_id"],
                        options={"require":["exp","iat","sub","iss","aud"]})
    # An ID token names the same application but has no scope. It is a proof of sign-in, not a key.
    if (not isinstance(claims.get("scope"),str) or claims.get("azp",settings["client_id"]) != settings["client_id"]
            or claims["exp"]-claims["iat"] > LONGEST or not isinstance(claims["sub"],str) or not claims["sub"]):
        return None
    with connect() as db:
        role = decide(db,tenant(),claims.get("groups"),role_groups(sign_in()))[0]
        given = matched(db,tenant(),claims.get("groups"))
    # A group for agents always wins over a group for people.
    if given:
        role = "agent"
    if role != "agent":
        return None
    user = Principal(tenant(),settings["issuer"]+"#"+claims["sub"],"",role)
    from core.people import shown
    name, key = shown(str(claims.get("preferred_username") or "Unnamed")), "provider:"+claims["sub"]
    with connect() as db:
        account = accounts(db,tenant()).get(user.subject)
        if not account:
            # The first visit introduces the account. An administrator says which agent it is.
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('agent-account'))",(tenant(),))
            if user.subject not in accounts(db,tenant()):
                db.execute("INSERT INTO agent_account(tenant,account,name,actor) VALUES (%s,%s,%s,%s)",(tenant(),user.subject,name,user.subject))
            return None
        agent = active_agents(db,tenant()).get(str(account["agent"]))
        profile = agent and (given or allowed(db,tenant(),account["agent"]))
        return Caller(tenant(),key,agent["name"]+" · "+account["name"],"provider",profile,agent=agent["id"],
                      audience=heard(db,tenant(),account["agent"],claims["groups"] if given else None),
                      rights=rights(db,tenant(),account["agent"],claims["groups"] if given else None)) if profile else None


def resolve(connect, token, settings):
    """One answer for every reason: None. The reason goes to the log without the token."""
    if not token or len(token) > 8000:
        return None
    try:
        import connecting
        caller = by_token(connect,token) if token.startswith(PREFIX) else connecting.by_access(connect,token,settings) if token.startswith(connecting.ACCESS) else personal.by_key(connect,token,settings) if token.startswith(personal.PREFIX) else by_provider(connect,token,settings)
        # Testing integrations is off until an administrator allows it for this installation.
        return None if caller and caller.profile == "operate" and settings.get("operate") != "on" else caller
    except Exception as exc:
        log.info("Agent refused: %s",type(exc).__name__)
        return None


def over(connect, token):
    """Whether this is an access that was good and just ran out, as every one does after an hour. Its program gets a new one."""
    import connecting
    if token.startswith(connecting.ACCESS):
        with connect() as db:
            return bool(db.execute("SELECT 1 FROM personal_token WHERE token_hash=%s AND kind='access' AND expires_at<=now()",(digest(token),)).fetchone())
    if token.startswith((PREFIX,personal.PREFIX)):
        return False
    import jwt
    try:
        return jwt.decode(token,options={"verify_signature":False})["exp"] <= time.time()
    except Exception:
        return False


class NewToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent: UUID
    device: str = Field(min_length=1,max_length=80,pattern=r"^[^\x00-\x1f]*$")
    days: int = Field(ge=1,le=366)


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group: UUID | None = None
    revision: int = Field(default=0,ge=0)
    name: str = Field(min_length=1,max_length=80,pattern=r"^[^\x00-\x1f]*$")
    profile: str
    external: str = Field(default="",max_length=200,pattern=r"^[^\x00-\x1f]*$")
    active: bool = True
    audience: list[str] = Field(default_factory=list,max_length=50)
    rights: list[str] = Field(default_factory=list,max_length=10)


WHERE = "Chosen in the settings of Agent access"


class NewAgent(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    name: str = Field(min_length=1,max_length=120,pattern=r"^[^\x00-\x1f]*$")
    party: UUID
    group: UUID


class Charge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent: UUID
    # A user or a group of the directory.
    party: UUID


class Member(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent: UUID
    group: UUID | None = None


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str = Field(min_length=1,max_length=1000)
    revision: int = Field(gt=0)
    agent: UUID | None = None


class Operate(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    revision: int = Field(ge=0)
    on: bool


class Provider(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    issuer: str = Field(default="",max_length=300)
    client_id: str = Field(max_length=200,pattern=r"^[!-~]*$")
    # The administrator read which assistants stop until they sign in too.


def judge(status, headers):
    """What an assistant meets at the public address, and what to do about it."""
    if status == 401 and headers.get("www-authenticate","").startswith("Bearer"):
        if "resource_metadata=" in headers["www-authenticate"]:
            return "ready", "An assistant finds the server and is told where to sign in."
        return "token", "An assistant finds the server. It needs a token, because signing in with the access provider is not set up."
    if 300 <= status < 400 or status in (401,403):
        return "gate", "Something in front of Rooksaga wants a sign-in first, so an assistant finds no server. Let exactly /mcp and /.well-known/oauth-protected-resource/mcp pass there. Rooksaga checks every request to /mcp itself."
    if status == 404:
        return "off", "The address answers, but there is no MCP server. Check that Agent access is enabled and that the public address leads here."
    return "unclear", f"The address answered with {status}. Look at the proxy in front of Rooksaga."


def reach(client=None):
    """Asks the own public address without any sign-in. Nothing a person types is requested."""
    from mcp_server import METADATA, PATH
    home = origin()
    if not home:
        return dict(address=None,state="unknown",text="The public address is known only when an access provider is connected.")
    try:
        with client or httpx.Client(trust_env=False,follow_redirects=False,timeout=8) as web:
            answer = web.post(home+PATH,json={})
            state, text = judge(answer.status_code,answer.headers)
            if state == "ready":
                notice = web.get(home+METADATA)
                if notice.status_code != 200 or notice.json().get("resource") != home+PATH:
                    state, text = "gate", "An assistant finds the server, but not the notice that says where to sign in. Let "+METADATA+" pass as well."
    except (httpx.HTTPError,ValueError,AttributeError):
        state, text = "silent", "The address did not answer from here. Check its name, its certificate and the proxy."
    return dict(address=home+PATH,state=state,text=text)


def register_agents(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/agents.js")
    def script(user=Depends(identity)):
        return FileResponse("agents.js",media_type="text/javascript")

    @app.get("/agents/access")
    def show(user=Depends(administrator)):
        with connect() as db:
            agents = active_agents(db,user.tenant)
            state = current(db,user.tenant,APP)
            tokens = db.execute("""SELECT t.id,t.agent,t.device,t.expires_at,t.actor,t.recorded_at,t.expires_at<=now() AS expired,
                    e.recorded_at AS revoked_at,e.actor AS revoked_by,
                    (SELECT max(recorded_at) FROM agent_call c WHERE c.tenant=t.tenant AND c.caller='token:'||t.id) AS used_at
                FROM agent_token t LEFT JOIN agent_token_end e ON e.token=t.id
                WHERE t.tenant=%s ORDER BY t.id DESC LIMIT 200""",(user.tenant,)).fetchall()
            calls = db.execute("""SELECT name,way,profile,program,tool,target,outcome,took_ms,recorded_at FROM agent_call
                WHERE tenant=%s ORDER BY id DESC LIMIT 50""",(user.tenant,)).fetchall()
            known, inside, linked = groups(db,user.tenant), members(db,user.tenant), list(accounts(db,user.tenant).values())
            from core.reading import audience_groups
            audiences = [dict(id=k,name=e["name"]) for k,e in audience_groups(db,user.tenant).items()]
            charge = in_charge(db,user.tenant)
            from core.articles import directory
            parties = [dict(id=k,name=e["name"],kind=e["kind"]) for k,e in directory(db,user.tenant).items() if e["active"]]
            work = {k:ways.balance(db,user.tenant,k) for k in agents}
            from mcp_server import TOOLS
        return dict(work=work,charge=charge,parties=parties,rights=RIGHTS,ways=[dict(key=k,title=w["title"],ask=w["ask"],text=ways.words(k),profiles=[p for p in PROFILES if k in ways.for_profile(p,TOOLS)]) for k,w in ways.WAYS.items()],audiences=audiences,operate=state["settings"].get("operate") == "on",enabled=state["enabled"],revision=state["revision"],installed=state["installed"],profiles={k:dict(p,available=k in AVAILABLE) for k,p in PROFILES.items()},
                    groups=list(known.values()),members={k:v for k,v in inside.items() if k in agents and known[v]["active"]},accounts=linked,
                    agents={k:a["name"] for k,a in agents.items()},
                    tokens=[dict(t,agent_active=str(t["agent"]) in agents) for t in tokens],calls=calls,
                    provider={k:state["settings"].get(k,"") for k in ("issuer","client_id")},
                    connected=connected_provider())

    @app.post("/agents/reach")
    def check_reach(user=Depends(administrator)):
        return reach()

    @app.post("/agents/tokens")
    def create(new:NewToken,user=Depends(administrator)):
        token = PREFIX+secrets.token_urlsafe(32)
        with connect() as db:
            if str(new.agent) not in active_agents(db,user.tenant):
                raise HTTPException(422,"Choose an active agent. Register it first.")
            if not allowed(db,user.tenant,new.agent):
                raise HTTPException(422,"Put this agent into a group first. Without a group it has no access.")
            if not in_charge(db,user.tenant).get(str(new.agent)):
                raise HTTPException(422,"Say who is responsible for this agent first.")
            row = db.execute("""INSERT INTO agent_token(tenant,key_hash,agent,device,expires_at,actor)
                VALUES (%s,%s,%s,%s,now()+%s,%s) RETURNING id,expires_at""",
                (user.tenant,digest(token),new.agent,new.device.strip() or "Unnamed",timedelta(days=new.days),user.subject)).fetchone()
        # Shown once. It cannot be read again.
        return dict(row,token=token)

    @app.post("/agents/tokens/{token}/revoke")
    def revoke(token:int,user=Depends(administrator)):
        with connect() as db:
            if not db.execute("SELECT 1 FROM agent_token WHERE id=%s AND tenant=%s",(token,user.tenant)).fetchone():
                raise HTTPException(404,"Unknown token")
            db.execute("INSERT INTO agent_token_end(token,actor) VALUES (%s,%s) ON CONFLICT DO NOTHING",(token,user.subject))
        return {"revoked":True}

    @app.post("/agents/charge")
    def charge(c:Charge,user=Depends(administrator)):
        """Who is responsible for a machine agent. It replaces whoever was."""
        with connect() as db:
            if str(c.agent) not in active_agents(db,user.tenant):
                raise HTTPException(422,"Choose an active agent.")
            put_in_charge(db,user,c)
        return {"saved":True}

    @app.post("/agents/new")
    def add(new:NewAgent,user=Depends(administrator)):
        """A machine agent with everything it needs, in one step: its record, who is responsible, and its group."""
        from core.shared_graph import Record, save
        with connect() as db:
            if not groups(db,user.tenant).get(str(new.group),{}).get("active"):
                raise HTTPException(422,"Choose an active group.")
            key = save(db,user,Record(type="entity",kind="Agent",name=new.name,evidence=WHERE,authority="Administrator"))["id"]
            put_in_charge(db,user,Charge(agent=key,party=new.party))
            db.execute("INSERT INTO agent_member(tenant,agent,grp,actor) VALUES (%s,%s,%s,%s)",(user.tenant,key,new.group,user.subject))
        return {"agent":key}

    def put_in_charge(db, user, c):
        from core.articles import directory
        from core.shared_graph import Record, latest, save
        entry = directory(db,user.tenant).get(str(c.party))
        if not entry or not entry["active"]:
            raise HTTPException(422,"Choose an active person or group.")
        source, why = "directory:"+str(c.party), dict(evidence=WHERE,authority="Administrator")
        now = in_charge(db,user.tenant).get(str(c.agent),[])
        for r in now:
            if r["source"] != source:
                old = latest(db,user.tenant)[r["record"]]
                save(db,user,Record(id=r["record"],revision=old["revision"],type="relationship",name="supervises",source=r["source"],target=old["target"],active=False,**why))
        if source not in {r["source"] for r in now}:
            save(db,user,Record(type="relationship",name="supervises",source=source,target="entity:"+str(c.agent),**why))

    @app.post("/agents/groups")
    def save_group(g:Group,user=Depends(administrator)):
        """The role of a group counts for all of its agents from their next request on."""
        name, external = g.name.strip(), g.external.strip()
        if external and connected_provider():
            from core.oidc_plugin import current as sign_in, role_groups
            if external in [v for k,v in role_groups(sign_in()).items() if k != "agent"]:
                raise HTTPException(422,"This provider group is for people. Use one of its own for agents.")
        if external:
            from core.articles import directory
            from core.groups import access_groups
            with connect() as db:
                if any(e["external"] == external for e in access_groups(directory(db,user.tenant)).values()):
                    raise HTTPException(422,"This provider group is for people. Use one of its own for agents.")
        if g.profile not in AVAILABLE:
            raise HTTPException(422,"This role is not available yet.")
        if g.profile == "operate" and g.active:
            with connect() as db:
                if current(db,user.tenant,APP)["settings"].get("operate") != "on":
                    raise HTTPException(422,"Allow testing by agents first.")
        with connect() as db:
            from core.reading import EVERY, audience_groups
            audience = list(dict.fromkeys(g.audience)) if g.profile == "guest" else []
            if not set(audience) <= {EVERY,*audience_groups(db,user.tenant)}:
                raise HTTPException(422,"Choose from the listed audiences.")
            more = sorted(set(g.rights))
            if not set(more) <= set(RIGHTS) or more and g.profile not in ("consult","maintain"):
                raise HTTPException(422,"This right does not fit this role.")
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('agent-group'))",(user.tenant,))
            known, agents = groups(db,user.tenant), active_agents(db,user.tenant)
            before = known.get(str(g.group))
            if bool(before) != bool(g.group) or g.revision != (before["revision"] if before else 0):
                raise HTTPException(409,"This group changed. Reload.")
            key = g.group or uuid4()
            if not name or any(x["active"] and x["name"].casefold() == name.casefold() for k,x in known.items() if k != str(key)):
                raise HTTPException(422,"Use a name that no other group has.")
            if external and any(x["active"] and x["external"] == external for k,x in known.items() if k != str(key)):
                raise HTTPException(422,"Another group already matches this provider group.")
            if not g.active and any(v == str(key) and k in agents for k,v in members(db,user.tenant).items()):
                raise HTTPException(409,"Move the agents of this group first.")
            db.execute("INSERT INTO agent_group(tenant,grp,name,profile,external,active,actor,audience,rights) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                       (user.tenant,key,name,g.profile,external,g.active,user.subject,audience,more))
        return {"group":key}

    @app.post("/agents/members")
    def move(m:Member,user=Depends(administrator)):
        """Puts an agent into one group, or takes it out. It leaves the group it was in."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('agent-group'))",(user.tenant,))
            if str(m.agent) not in active_agents(db,user.tenant):
                raise HTTPException(422,"Choose an active agent.")
            if m.group and not groups(db,user.tenant).get(str(m.group),{}).get("active"):
                raise HTTPException(422,"Choose an active group.")
            db.execute("INSERT INTO agent_member(tenant,agent,grp,actor) VALUES (%s,%s,%s,%s)",(user.tenant,m.agent,m.group,user.subject))
        return {"saved":True}

    @app.post("/agents/accounts")
    def account(a:Account,user=Depends(administrator)):
        """Says which agent an account belongs to. Without an agent it is disconnected."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('agent-account'))",(user.tenant,))
            known = accounts(db,user.tenant).get(a.account)
            if not known:
                raise HTTPException(404,"Unknown account")
            if known["revision"] != a.revision:
                raise HTTPException(409,"This account changed. Reload.")
            if a.agent and str(a.agent) not in active_agents(db,user.tenant):
                raise HTTPException(422,"Choose an active agent. Register it first.")
            db.execute("INSERT INTO agent_account(tenant,account,name,agent,actor) VALUES (%s,%s,%s,%s,%s)",
                       (user.tenant,a.account,known["name"],a.agent,user.subject))
        return {"saved":True}

    @app.post("/agents/provider")
    def provider(p:Provider,user=Depends(administrator)):
        """Which application agents use at the connected provider. Neither value is a secret."""
        wanted = dict(issuer="",client_id=p.client_id.strip())
        if wanted["client_id"]:
            home = connected_provider()
            if not home:
                raise HTTPException(409,"Connect an access provider for the web sign-in first. Its groups decide here too.")
            wanted["issuer"] = p.issuer.strip() or home
            if not re.fullmatch(r"https://[^\s?#@]+",wanted["issuer"]) or not same_provider(wanted["issuer"]):
                raise HTTPException(422,"Agents use the access provider that is connected as sign-in app. The issuer must be an address of it.")
            try:
                if not read_keys(wanted["issuer"]):
                    raise ValueError()
            except Exception:
                raise HTTPException(502,"The provider did not answer as expected. Check the issuer, including the final slash. Nothing was saved.") from None
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,APP))
            state = current(db,user.tenant,APP)
            if not state["installed"] or state["revision"] != p.revision:
                raise HTTPException(409,"Agent access changed, or is not installed in the App Store. Reload.")
            db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings)
                VALUES (%s,%s,%s,'connect',true,%s,%s)""",(user.tenant,APP,user.subject,state["enabled"],Jsonb(state["settings"] | wanted)))
        return {"saved":True}

    @app.post("/agents/operate")
    def allow(o:Operate,user=Depends(administrator)):
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,APP))
            state = current(db,user.tenant,APP)
            if not state["installed"] or state["revision"] != o.revision:
                raise HTTPException(409,"Agent access changed, or is not installed in the App Store. Reload.")
            db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings)
                VALUES (%s,%s,%s,'connect',true,%s,%s)""",(user.tenant,APP,user.subject,state["enabled"],Jsonb(state["settings"] | dict(operate="on" if o.on else "off"))))
        return {"saved":True}
