"""One list per source: what each record probably is, so that a person decides once and not for every record.

Nothing here is new knowledge. It puts the evidence of the preview into a suggestion and says how strong it is.
Strong ones are ticked on the page. What contradicts itself is not offered and stays an individual decision."""
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core.autopilot import SAME, differs
from core.appstate import current
from core.rights import manager
from core.providers import APPS, ONLY, SINGLE, WEBSITES
from core.reconcile import LINK_ONLY, index_inventory, signals
from core import websites, wiring
from core.written import LONGER

# These sources are responsible for what they report, so a record without a match is something new.
KNOWN = {s for app in APPS.values() for s,r in app.manifest["discovery"].items() if r.get("sure_when_new")}
NAMES = {"name or hostname","short hostname","earlier name"}
MOST = 1000


def offers(state, result):
    from core.inventory import parents, retired
    rows, plan, shared, claims = result["rows"], result["plan"], {}, {}
    for row in rows:
        for key in signals(row["name"],row["raw"]):
            # A route and the name in the name service that leads to it are two things. Only the same kind can be a twin.
            shared.setdefault((row["source"],key),set()).add(row["ref"])
        if len(row["matches"]) == 1:
            claims.setdefault(row["matches"][0],[]).append(row["ref"])
    found, behind = {}, {}
    if any(r["source"] in WEBSITES for r in rows):
        index, names = index_inventory(state), websites.routes_by_name(state)
        coming = {n for r in rows if r["source"] in WEBSITES for n in websites.names_of(r)}
        for r in rows:
            if r["source"] in WEBSITES:
                target = websites.leads(state,index,names,r["raw"],r["linked"] or "")[0]
                on = websites.host(r["raw"].get("redirects_to"))
                behind[r["ref"]] = state["item"][target]["name"] if target else on if on in coming else ""
    for row in rows:
        ref, action = row["ref"], plan[row["ref"]][0]
        if action == "refresh":
            found[ref] = dict(action="refresh",target=row["linked"],sure=True,why="New details from the source that leads on them")
            continue
        if row["linked"] or action not in ("review","create","known") or row["raw"].get("template"):
            continue
        # Said before that it is not needed, or taken back: only a look at the record itself decides.
        if ref in state["link"]:
            continue
        if not row["matches"]:
            if row["source"] in LINK_ONLY:
                continue
            twins = any(len(shared[(row["source"],k)]) > 1 for k in signals(row["name"],row["raw"]) if k[0] != "IP address")
            found[ref] = dict(action="create",target="",sure=row["source"] in KNOWN and not twins and row["category"] in state["class"],
                              why="Another record has the same name" if twins else "Nothing here has its name or address")
            continue
        if len(row["matches"]) > 1:
            continue
        target, reasons = row["matches"][0], set(row["match_reasons"][row["matches"][0]])
        item, lineage = state["item"][target], set(parents(state["class"],state["item"][target]["category"]))
        taken = any(link["target"] == target and k != row.get("successor_of") and state["source"][k].get("provider") == row["provider"] for k,link in state["link"].items())
        if retired(state,target) or taken and row["provider"] in SINGLE or ONLY.get(row["provider"],"") not in lineage | {""}:
            continue
        against = sorted(field for field,v in row["fields"].items() if field not in row["state"]
                         for f in item.get("resolved",{}).get(field,{}).get("facts",[]) if differs(field,f["value"],v))
        strong = reasons & SAME or "IP address" in reasons and (reasons & NAMES or row["source"] in LINK_ONLY)
        alone = len(claims[target]) == 1
        found[ref] = dict(action="link",target=target,sure=bool(strong and alone and not against),
                          why="Same "+" and ".join(sorted(r if r in SAME or r in ("IP address","earlier name",row.get("same")) else "name" for r in reasons if r != "short hostname" or not reasons & {"name or hostname"}))+
                          ("" if alone else ", like another record of this source")+(". Not the same: "+", ".join(dict.fromkeys(against)) if against else ""))
        if reasons == {LONGER}:
            found[ref].update(sure=False,why=f"Its name holds “{row['name']}”, and it stands at the same location")
        if gone := row.get("successor_of"):
            found[ref].update(sure=False,why=f"Same {row['same']} as “{state['source'][gone]['name']}”, which is no longer reported")
    for ref,offer in found.items():
        if plan[ref][0] == "known":
            offer.update(sure=False,known=True)
    for ref,name in behind.items():
        if ref in found:
            found[ref].update(website=True,**dict(leads=name) if name else {})
    return found


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ref: str
    action: str


class Decisions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider: str
    connection: str = Field(default="", max_length=63)
    proof: str
    reason: str = Field(min_length=1, max_length=1000)
    chosen: list[Decision] = Field(min_length=1, max_length=MOST)


def register_offers(app, identity, connect):
    from core.inventory import Change, change, simulate, snapshot
    from core.providers import APPS

    @app.get("/offers.js")
    def script(user=Depends(identity)):
        from fastapi.responses import FileResponse
        return FileResponse("offers.js",media_type="text/javascript")

    @app.post("/inventory/apply-chosen")
    def apply(c:Decisions,user=Depends(identity)):
        """The source is read again. Either everything that was chosen is saved, or nothing."""
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        if c.provider not in APPS or not c.reason.strip():
            raise HTTPException(422,"Say how you know this.")
        with connect() as db:
            state, config = snapshot(db,user.tenant), current(db,user.tenant,c.provider)
        result = simulate(state,config,c.provider,c.connection)
        if result["batch"] != c.proof:
            raise HTTPException(409,"Discovery changed. Preview again.")
        rows, offered = {r["ref"]:r for r in result["rows"]}, result["offers"]
        if len({x.ref for x in c.chosen}) != len(c.chosen):
            raise HTTPException(422,"Decide each record once.")
        for x in c.chosen:
            free = x.ref in rows and not rows[x.ref]["linked"] and state["link"].get(x.ref,{}).get("action") != "skip"
            if not (x.action == "skip" and free or x.ref in offered and x.action == offered[x.ref]["action"]):
                raise HTTPException(409,"This list changed. Preview again.")
        targets = [offered[x.ref]["target"] for x in c.chosen if x.action == "link"]
        if len(set(targets)) != len(targets):
            raise HTTPException(422,"Two of these records lead to the same CI. Choose one of them.")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,c.provider))
            if snapshot(db,user.tenant)["revision"] != state["revision"] or current(db,user.tenant,c.provider)["revision"] != config["revision"]:
                raise HTTPException(409,"Inventory or connection changed. Preview again.")
            for x in c.chosen:
                change(db,user,state,Change(revision=state["revision"],kind="link",provider=c.provider,ref=x.ref,
                                            action="link" if x.action == "refresh" else x.action,reason=c.reason.strip(),
                                            target=offered[x.ref]["target"] if x.action in ("link","refresh") else ""),rows[x.ref])
            # A website and the machine behind it are accepted together. The page showed both.
            joined, taken = 0, [rows[x.ref] for x in c.chosen if x.action != "skip" and rows[x.ref]["source"] in WEBSITES]
            if taken:
                now = snapshot(db,user.tenant)
                for p in websites.connect(now,index_inventory(now),[dict(r,linked=now["link"][r["ref"]]["target"],unchanged=True) for r in taken]):
                    if wiring.refused(now,p):
                        continue
                    change(db,user,now,Change(revision=now["revision"],kind="relation",subject=p["guest"],target=p["host"],name=p["name"],reason=c.reason.strip()),None)
                    joined += 1
        count = lambda a:sum(x.action == a for x in c.chosen)
        return dict(created=count("create"),linked=count("link"),refreshed=count("refresh"),skipped=count("skip"),connected=joined)
