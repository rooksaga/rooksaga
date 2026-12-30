"""Agents propose, people decide. A proposal is kept apart from the records until an administrator accepts it.

Two things limit an agent: the role of its group, and a delegation that says for which part. Accepting runs the
normal save function with the person as the one responsible, so no rule is weaker here than on the page."""
import hashlib
import json
from types import SimpleNamespace
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

import amend
import attributes
import contracts
import editing
import leaving
import locations
import mayuse
import redundancy
import rules
import together
import words
from auth import role
from duties import Rights
from integrations import full, manager
from inventory import RELATION_LABELS, Change, change, parents, relation_key, retired, snapshot

MOST_OPEN = 30
# Several records with one decision. Each kind has a file that says what belongs to it.
PACKS = {m.KIND:m for m in (together,locations,amend,mayuse,redundancy)}
ACTIONS = ("create_item","add_link","undo_link","retire_item")


def refuse(status, text):
    raise HTTPException(status,text)


def actor(agent):
    return "agent:"+str(agent)


def delegations(db, tenant, agent, policy="Propose draft"):
    """Current delegations of an active agent, by default those that allow proposing."""
    from shared_graph import latest, live, today
    records, day = latest(db,tenant), today(db)
    own = records.get(str(agent))
    if not own or own["type"] != "entity" or own["kind"] != "Agent" or not live(own,day):
        refuse(403,"This agent is not active.")
    return [r for r in records.values() if r["type"] == "delegation" and r["source"] == "entity:"+str(agent)
            and r["policy"] == policy and live(r,day)]


def reach(state, given):
    """Delegated part of the inventory: item to delegation. An item includes what it relies on."""
    from quality import USES
    uses, found = {}, {}
    for e in state["relation"].values():
        if e["active"] and e["name"] in USES:
            uses.setdefault(e["subject"],[]).append(e["target"])
    for d in given:
        kind,_,ref = d["target"].partition(":")
        if kind == "item" and ref in state["item"]:
            queue, seen = [ref], {ref}
            while queue:
                key = queue.pop()
                found.setdefault(key,d)
                for other in uses.get(key,[]):
                    if other not in seen:
                        seen.add(other)
                        queue.append(other)
        elif kind in ("class","place"):
            field = "category" if kind == "class" else "place"
            for key,item in state["item"].items():
                if ref in parents(state[kind],item[field]):
                    found.setdefault(key,d)
    return found


def for_article(tenant, agent, items=()):
    """Used by the function that saves articles. Finds the delegation, or refuses. items: all of them have to be in reach."""
    def grant(db, key, data=None):
        given = delegations(db,tenant,agent)
        direct = next((d for d in given if d["target"] == "article:"+str(key)),None)
        part = reach(snapshot(db,tenant),given) if items or not direct else {}
        if any(ref not in part for ref in items):
            refuse(403,"No current delegation covers this. Ask the administrator for one.")
        if direct:
            return direct["id"], direct["revision"]
        if items:
            about = items
        else:
            row = db.execute("""SELECT links FROM knowledge_revision WHERE tenant=%s AND article=%s AND status='published'
                                ORDER BY revision DESC LIMIT 1""",(tenant,key)).fetchone()
            about = [l["ref"] for l in row["links"] if l["kind"] == "item"] if row else []
        d = next((part[ref] for ref in about if ref in part),None)
        if not d:
            refuse(403,"No current delegation covers this. Ask the administrator for one.")
        return d["id"], d["revision"]
    return grant


def title(state, c):
    items = state["item"]
    if c["kind"] in PACKS:
        return PACKS[c["kind"]].title(state,c)
    if c["kind"] == "relation":
        say = f"{items[c['subject']]['name']} {RELATION_LABELS.get(relation_key(c['name']),c['name'])} {items[c['target']]['name']}"
        return "Remove link: "+say if c["action"] == "undo" else "New link: "+say
    if c["action"] == "life":
        return "Retire "+items[c["ref"]]["name"]
    return f"New item: {c['name']} · {state['class'][c['category']]['name'] if c['category'] in state['class'] else 'class is gone'}"


def meant(state, c):
    """What a proposed connection means, in plain words."""
    if c["kind"] != "relation":
        return []
    names = [state["item"][c[k]]["name"] for k in ("subject","target")]
    said = words.link(RELATION_LABELS.get(relation_key(c["name"]),c["name"]),*names)
    rows = [("It would mean" if c["action"] != "undo" else "Until now"," ".join(said))] if said else []
    if c["action"] != "undo":
        import advice
        rows += [("Worth a look",r["says"]) for r in advice.advise(advice.Look(state),c["subject"],relation_key(c["name"]),c["target"])[:1]]
    return rows


def involved(c):
    if c["kind"] in PACKS:
        return PACKS[c["kind"]].involved(c)
    if c["kind"] == "relation":
        return [c["subject"],c["target"]]
    return [c["ref"]] if c["ref"] else []


def base_of(state, c):
    """Current revision of every record the change is about."""
    base = {"item:"+k:state["item"][k]["revision"] for k in involved(c) if k in state["item"]}
    if c["kind"] == locations.KIND:
        base |= locations.base(state,c)
    if c["kind"] == "relation":
        base |= {"relation:"+k:e["revision"] for k,e in state["relation"].items()
                 if (e["subject"],e["target"]) == (c["subject"],c["target"]) and e["name"] == relation_key(c["name"])}
    return base


# The assistant of a person is told apart from an agent with a record of its own.
WHO = "COALESCE('agent:'||p.agent,'assistant:'||p.person)"
ROWS = f"""SELECT p.*,{WHO} AS who,e.outcome,e.reason AS answer,e.actor AS decided_by,e.recorded_at AS decided_at
    FROM proposal p LEFT JOIN proposal_end e ON e.proposal=p.id WHERE p.tenant=%s """


def propose(connect, tenant, agent, caller, action, reason, evidence, revision=0, person="", rule="", **v):
    """Checks everything now, also that the change could be saved, and stores only the proposal.
    With person, the assistant of this administrator suggests. It needs no delegation, because the person may change all of it."""
    import personal
    who = personal.actor(person) if person else actor(agent)
    if action not in ACTIONS:
        refuse(422,"Choose one of: "+", ".join(ACTIONS)+".")
    reason, evidence = reason.strip(), evidence.strip()
    if not reason or not evidence or len(reason) > 1000 or len(evidence) > 2000 or "\0" in reason+evidence:
        refuse(422,"Give a reason and the evidence for it, at most 1000 and 2000 characters.")
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),4004)",(tenant,))
        state, given = snapshot(db,tenant), [] if person else delegations(db,tenant,agent)
        part = reach(state,given)
        if action == "create_item":
            if wrong := attributes.strange(v["fields"]):
                refuse(422,wrong)
            c = dict(kind="item",name=v["name"],category=v["category"],place=v["place"],reason=v["purpose"],fields=v["fields"])
            above = {("class",k) for k in parents(state["class"],v["category"])} if v["category"] in state["class"] else set()
            above |= {("place",k) for k in parents(state["place"],v["place"])} if v["place"] in state["place"] else set()
            d = next((d for d in given if tuple(d["target"].split(":",1)) in above),None)
        else:
            key = v["item"]
            if key not in state["item"] or action != "retire_item" and v["target"] not in state["item"]:
                refuse(422,"Use the IDs from search.")
            if revision != state["item"][key]["revision"]:
                refuse(409,f"The item is at revision {state['item'][key]['revision']} now. Read it again before you propose.")
            if action == "retire_item":
                c = dict(kind="item",ref=key,action="life",life="retired",reason=reason,anyway=True)
            else:
                c = dict(kind="relation",name=v["relationship"],subject=key,target=v["target"],reason=reason,
                         action="undo" if action == "undo_link" else "")
                current = [e for e in state["relation"].values() if e["active"] and (e["subject"],e["target"]) == (key,v["target"])
                           and e["name"] == relation_key(v["relationship"])]
                if bool(current) != (action == "undo_link"):
                    refuse(422,"This link does not exist." if action == "undo_link" else "This link already exists.")
            d = part.get(key)
        if person:
            d = dict(id=None,revision=None)
        if not d:
            refuse(403,"No current delegation covers this. Ask the administrator for one.")
        try:
            request = Change(revision=state["revision"],**c)
        except ValueError:
            refuse(422,"Check the values. Facts are text, whole numbers or yes and no.")
        # A dry run under the same rules as the page. Nothing of it stays.
        with db.transaction(force_rollback=True):
            change(db,SimpleNamespace(tenant=tenant,subject=who),state,request,None)
        body, base = request.model_dump(mode="json",exclude={"revision"}), base_of(state,c | dict(ref=c.get("ref","")))
        return keep(db,tenant,who,state,body,base,reason,evidence,caller,None if person else agent,person or None,d,rule)


def propose_locations(connect, tenant, person, caller, places, there, reason, evidence, rule=""):
    """Where things are, as one suggestion. Tried out now under all rules, and nothing of that stays."""
    return propose_pack(connect,tenant,person,caller,reason,evidence,lambda db,state,why:locations.package(state,places,there,why),rule)


def propose_may_use(connect, tenant, person, caller, item, everyone, groups, new, reason, evidence):
    """Who may use a service, with a new group if there is none yet."""
    return propose_pack(connect,tenant,person,caller,reason,evidence,lambda db,state,why:mayuse.package(db,tenant,state,item,everyone,groups,new,why))


def propose_enough(connect, tenant, person, caller, item, members, enough, by_itself, tried, article, reason, evidence):
    """Which of the CIs that something needs do the same work, and how many of them have to run."""
    return propose_pack(connect,tenant,person,caller,reason,evidence,lambda db,state,why:redundancy.package(db,tenant,state,item,members,enough,by_itself,tried,article,why))


def propose_amend(connect, tenant, person, caller, kind, record, revision, changes, reason, evidence):
    """Other values for a contract or an asset that is saved already."""
    return propose_pack(connect,tenant,person,caller,reason,evidence,lambda db,state,why:amend.package(db,tenant,state,kind,record,revision,changes,why))


def propose_ci_change(connect, tenant, person, caller, item, revision, changes, reason, evidence, rule=""):
    """Other values for a CI, such as the hours in which it runs."""
    return propose_pack(connect,tenant,person,caller,reason,evidence,lambda db,state,why:amend.package_ci(state,item,revision,changes,why),rule)


def propose_together(connect, tenant, person, caller, item, revision, new, asset, links, article, reason, evidence, contract=None, rule=""):
    """What a person told their assistant about one thing, as one suggestion."""
    def package(db, state, why):
        c = together.package(item,new,asset,links,article,why,contract)
        # A program was often found on its machine already. Then the person says yes to both at once, and no task is left.
        if c["new"] and not any(relation_key(l["name"]) == "runs-on" and not l["starts_there"] for l in c["links"]):
            import applications
            if found := applications.machine_of(db,tenant,state,c["new"]):
                c["links"].append(dict(name="runs on",ci=found[0],starts_there=False))
                c["new"]["fields"] = c["new"]["fields"] | dict(software=found[1])
        if any(k not in state["item"] for k in involved(c)):
            refuse(422,"Use the IDs from search.")
        if item and revision != state["item"][item]["revision"]:
            refuse(409,f"The CI is at revision {state['item'][item]['revision']} now. Read it again before you propose.")
        if support := (c.get("contract") or {}).get("support"):
            from articles import directory
            entries = directory(db,tenant)
            support["may_contact"] = contracts.people(entries,support["may_contact"])
            c["people"] = {p:entries[p]["name"] for p in support["may_contact"]}
        return c
    return propose_pack(connect,tenant,person,caller,reason,evidence,package,rule)


def propose_pack(connect, tenant, person, caller, reason, evidence, package, rule=""):
    """Tried out now under all rules, and nothing of that stays."""
    import personal
    who, reason, evidence = personal.actor(person), reason.strip(), evidence.strip()
    if not reason or not evidence or len(reason) > 1000 or len(evidence) > 2000 or "\0" in reason+evidence:
        refuse(422,"Give a reason and the evidence for it, at most 1000 and 2000 characters.")
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),4004)",(tenant,))
        state = snapshot(db,tenant)
        c = package(db,state,reason)
        try:
            with db.transaction(force_rollback=True):
                PACKS[c["kind"]].apply(db,SimpleNamespace(tenant=tenant,subject=who),c,who,person,reason)
        except ValueError:
            refuse(422,"Check the values, such as the currency, the length of a text, or a day.")
        return keep(db,tenant,who,state,c,base_of(state,c),reason,evidence,caller,None,person,dict(id=None,revision=None),rule)


def within(db, tenant, person, allows):
    """The assistant of a reviewer suggests only what this person may decide. Everything else is feedback."""
    import personal
    user = personal.person_now(db,tenant,person,person)
    if user and role(user) == "reviewer" and not allows(Rights(db,user)):
        refuse(403,"Your person does not look after this, so they cannot decide about it. get_item says who does. Use send_feedback to pass on what is wrong.")


def room(db, tenant, who, article=None):
    """Too many open suggestions help nobody. Changes and drafts of articles count together, a better version of an own draft does not."""
    open_, = db.execute(f"""SELECT (SELECT count(*) FROM proposal p WHERE p.tenant=%s AND {WHO}=%s AND NOT EXISTS (SELECT 1 FROM proposal_end e WHERE e.proposal=p.id))
        +(SELECT count(*) FROM (SELECT DISTINCT ON (article) article,author,status FROM knowledge_revision WHERE tenant=%s ORDER BY article,revision DESC) k
          WHERE k.author=%s AND k.status='draft' AND k.article IS DISTINCT FROM %s) AS n""",(tenant,who,tenant,who,article)).fetchone().values()
    if open_ >= MOST_OPEN:
        # What was recorded in the meantime waits for nobody.
        open_ -= sum(together.overtaken(db,tenant,r["change"]) for r in db.execute(ROWS+f"AND {WHO}=%s AND e.proposal IS NULL",(tenant,who)).fetchall())
    if open_ >= MOST_OPEN:
        refuse(429,f"{MOST_OPEN} of your proposals wait already. Wait for a decision first, and tell the person what is left.")


def keep(db, tenant, who, state, body, base, reason, evidence, caller, agent, person, d, rule=""):
    """Stores the suggestion, unless the same one waits or was rejected already."""
    if person:
        within(db,tenant,person,lambda rights:rights.change(body))
    earlier = db.execute(ROWS+f"AND {WHO}=%s ORDER BY p.recorded_at DESC",(tenant,who)).fetchall()
    room(db,tenant,who)
    rule = rules.named(db,tenant,rule)
    said = {k:x for k,x in body.items() if k != "reason"}
    for r in earlier:
        if {k:x for k,x in r["change"].items() if k != "reason"} == said and r["base"] == base:
            if not r["outcome"]:
                refuse(409,f"This waits already as proposal {r['id']}.")
            if r["outcome"] == "rejected":
                refuse(409,"This was rejected: "+r["answer"])
    key = uuid4()
    db.execute("""INSERT INTO proposal(id,tenant,agent,person,caller,change,base,reason,evidence,delegation,delegation_revision,rule)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(key,tenant,agent,person,caller,Jsonb(body),Jsonb(base),reason,evidence,d["id"],d["revision"],Jsonb(rule) if rule else None))
    return dict(proposal=str(key),what=title(state,body),status="waiting",note="Nothing changed yet. A person decides. Ask with get_proposal.")


def own(db, tenant, who, key):
    """What became of the own proposals of an agent or assistant. Others do not exist for it."""
    state = snapshot(db,tenant)
    rows = db.execute(ROWS+f"AND {WHO}=%s"+(" AND p.id=%s" if key else "")+" ORDER BY p.recorded_at DESC LIMIT 50",
                      (tenant,who,*([key] if key else []))).fetchall()
    result = [dict(proposal=str(r["id"]),what=title(state,r["change"]),status=r["outcome"] or ("recorded already, so nobody has to decide" if together.overtaken(db,tenant,r["change"]) else "waiting"),answer=r["answer"],
                   proposed=r["recorded_at"],decided=r["decided_at"]) for r in rows]
    drafts = db.execute("""SELECT DISTINCT ON (article) article,revision,title,recorded_at FROM knowledge_revision
        WHERE tenant=%s AND author=%s"""+(" AND article=%s" if key else "")+" ORDER BY article,revision DESC LIMIT 50",
        (tenant,who,*([key] if key else []))).fetchall()
    for r in drafts:
        after = db.execute("""SELECT status,note,recorded_at FROM knowledge_revision WHERE tenant=%s AND article=%s AND revision>%s
            ORDER BY (status='published') DESC,revision DESC LIMIT 1""",(tenant,r["article"],r["revision"])).fetchone()
        status = {None:"waiting","draft":"being edited by a person","published":"accepted, possibly with changes","archived":"rejected"}[after and after["status"]]
        result.append(dict(article=str(r["article"]),revision=r["revision"],what="Article: "+r["title"],status=status,
                           answer=after and after["note"] or None,proposed=r["recorded_at"],decided=after and after["recorded_at"]))
    return result


def waiting(db, tenant):
    """What a person still has to decide. A suggestion that was recorded in another way in the meantime is no question any more."""
    rows = db.execute(ROWS+"AND e.proposal IS NULL ORDER BY p.recorded_at,p.id",(tenant,)).fetchall()
    return [dict(r,change=together.recorded(db,tenant,r["change"])) for r in rows if not together.overtaken(db,tenant,r["change"])]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["accepted","rejected"]
    reason: str = Field(default="",max_length=500,pattern=r"^[^\x00]*$")
    # What the person corrected before accepting. Only values that were proposed.
    values: dict[str,str|int|bool] = Field(default_factory=dict,max_length=80)


def may_decide(user, change, rights=None):
    """Who keeps the records decides, and about an asset or a contract only an administrator, because of the prices in it.
    rights: what somebody may decide because they look after it."""
    return full(user) or manager(user) and not editing.priced(change) or bool(rights) and rights.change(change)


def decided(connect, user, proposal, d, check=None):
    """The one way to accept or reject a proposed change. check: looks again under the lock, before anything is saved."""
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),4004)",(user.tenant,))
        row = db.execute(ROWS+"AND p.id=%s",(user.tenant,proposal)).fetchone()
        if not row:
            refuse(404,"Unknown proposal")
        if not may_decide(user,row["change"],Rights(db,user)):
            refuse(403,"Only an administrator decides about assets and contracts." if editing.priced(row["change"]) else "Whoever looks after this, an editor or an administrator decides.")
        if row["outcome"]:
            refuse(409,"Someone already decided this.")
        if d.outcome == "rejected" and not d.reason.strip():
            refuse(422,"Say why, so the agent does not propose it again.")
        if check:
            check(db)
        made, ref, answers, values = None, None, [], getattr(d,"values",{})
        if d.outcome == "accepted":
            state, c = snapshot(db,user.tenant), row["change"]
            if base_of(state,c) != row["base"]:
                refuse(409,"The record changed since this was proposed. Reject it, and the agent can propose again.")
            before = state["revision"]
            if c["kind"] in PACKS:
                ref, saved = PACKS[c["kind"]].apply(db,user,c,row["who"],row["person"],d.reason.strip() or "Accepted")
            else:
                if values:
                    if c["kind"] != "item" or c["action"] or not values.keys() <= c["fields"].keys():
                        refuse(422,"Change only what was proposed.")
                    c = dict(c,fields=c["fields"]|values,corrected=sorted(values))
                ref = saved = change(db,user,state,Change(revision=before,**c),None)["ref"]
                import cards
                answers = [cards.keep(db,user,"proposal:"+str(proposal),"1","accept",title(snapshot(db,user.tenant),row["change"])+" · accepted.",before)]
            made = db.execute("SELECT max(revision) AS r FROM inventory_revision WHERE tenant=%s AND ref=%s",(user.tenant,saved)).fetchone()["r"] if saved else None
        db.execute("INSERT INTO proposal_end(proposal,outcome,reason,change,actor) VALUES (%s,%s,%s,%s,%s)",
                   (proposal,d.outcome,d.reason.strip(),made,user.subject))
        from feedback import follow
        follow(db,user.tenant,user.subject,proposal,d.outcome == "accepted")
        # Taking back is for those who keep all records, so only they get the button.
        return dict(outcome=d.outcome,ref=ref,answers=answers if manager(user) else [])


def steward_of(db, tenant, account):
    """The entry of this person in the directory, if they can look after an article."""
    from articles import directory
    from people import links
    link = links(db,tenant).get(account)
    return str(link["person"]) if link and link["state"] == "linked" and directory(db,tenant).get(str(link["person"]),{}).get("active") else ""


def whole(db, tenant, account, key):
    """One waiting suggestion of the own assistants, as a person has to see it before deciding, and the row behind it.
    seen stands for exactly this content. What anybody else suggested does not exist here."""
    import libraries
    import personal
    from articles import PUBLIC, directory
    who, state = personal.actor(account), snapshot(db,tenant)
    row = db.execute(ROWS+f"AND {WHO}=%s AND p.id=%s",(tenant,who,key)).fetchone()
    if row:
        if row["outcome"]:
            refuse(409,"This was decided already.")
        c = row["change"]
        if together.overtaken(db,tenant,c):
            refuse(409,"All of this is recorded already.")
        c = together.recorded(db,tenant,c)
        new = c["kind"] == "item" and not c["ref"]
        shown = dict(kind="change",what=title(state,c),reason=row["reason"],evidence=row["evidence"],rule=rules.said(row["rule"]),changed_meanwhile=base_of(state,c) != row["base"])
        if new:
            shown |= dict(purpose=c["reason"],facts=c["fields"],place=state["place"].get(c["place"],{}).get("name"),
                          same_name=[k for k,i in state["item"].items() if not retired(state,k) and i["name"].strip().casefold() == c["name"].strip().casefold()])
        if means := meant(state,c):
            shown["means"] = means
        if pack := PACKS.get(c["kind"]):
            shown |= dict(rows=pack.rows(state,c,bool(steward_of(db,tenant,account))),warn=pack.warnings(db,tenant,state,c),article=c.get("article"),long=pack.long(c))
        if c["action"] == "life":
            shown["note"] = "Retiring is decided on the page, under My tasks, All suggestions. There you see what else hangs on it."
    else:
        row = db.execute("SELECT * FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY revision DESC LIMIT 1",(tenant,key)).fetchone()
        if not row or row["author"] != who or row["status"] != "draft":
            refuse(404,"No suggestion of yours waits under this ID.")
        public = db.execute(f"SELECT title,markdown,status FROM ({PUBLIC}) a WHERE article=%s",(tenant,key)).fetchone()
        public = public if public and public["status"] == "published" else None
        entries = directory(db,tenant)
        # Somebody has to look after it. For a new one that is the person who accepts it.
        steward = row["steward"] or steward_of(db,tenant,account)
        shelf = libraries.libraries(db,tenant).get(libraries.homes(db,tenant).get(str(key),libraries.FIRST),{})
        about = lambda l:state[l["kind"]].get(l["ref"],{}).get("name","is gone")
        shown = dict(kind="article",rules=row["type"] == rules.TYPE,title=row["title"],text=row["markdown"],revision=row["revision"],linked_to=[dict(id=l["ref"],name=about(l)) for l in row["links"]],
                     reason=row["note"],replaces=dict(title=public["title"],text=public["markdown"]) if public else None,library=shelf.get("name"),
                     responsible=entries.get(steward,{}).get("name"))
        if not steward:
            shown["note"] = "Nobody is responsible for it yet. Your person chooses that on the page and publishes it there."
        row = dict(row,steward=steward,public=bool(public))
    seen = hashlib.sha256(json.dumps(shown,sort_keys=True,default=str).encode()).hexdigest()[:24]
    return dict(id=str(key),**shown,seen=seen), row


def in_talk(program, words):
    """What the history says about a decision in a talk: the words of the person, and through which program."""
    said = " ".join(words.split())
    if not said:
        refuse(422,"Give the words with which your person decided.")
    return f"In a talk through {program}: “{said[:300]}”"


def kept(row):
    """An article as it was drafted, to be saved with a decision."""
    return {k:row[k] for k in ("article","revision","title","markdown","links","review_on","decision_id","scope","steward","cadence","expires")}


def settle(connect, user, note, key, decision, seen):
    """Accepts or rejects a suggestion of the own assistants, and only what was shown, in a talk or behind its link.
    It is saved by the same functions as everywhere, in the name of the person."""
    import articles
    def same(db):
        shown, row = whole(db,user.tenant,user.subject,key)
        if shown["seen"] != seen:
            refuse(409,"This is not what was shown, because something changed. Look at it again. In a talk: read it with review_proposal and show it again.")
        return shown, row
    with connect() as db:
        shown, row = same(db)
        # A change is looked at again where it is saved.
        if shown["kind"] == "article" and not manager(user) and not Rights(db,user).write(articles.Article(**kept(row),status="draft")):
            refuse(403,"Whoever keeps this article, an editor or an administrator decides.")
    if shown["kind"] == "change":
        if decision == "accepted" and row["change"]["action"] == "life":
            refuse(403,shown["note"])
        return decided(connect,user,key,Decision(outcome=decision,reason=note),same)
    if decision == "rejected" and row["public"]:
        refuse(409,"The published article stays as it is. Suggest a better text with propose_article_change, or leave the draft for the page.")
    # A newer revision in between is refused while saving.
    made = articles.record(user,articles.Article(**kept(row),status="published" if decision == "accepted" else "archived",note=note),connect)
    return dict(outcome=decision,ref=str(made["article"]))


# An assistant gives its person a link that opens exactly one suggestion. It is worth nothing to anybody else: the page asks
# for the sign-in first, and then finds only what the own assistants suggested. The cookie carries the way over the sign-in.
OPENS = "rooksaga_open"


def link(key):
    from mcp_server import origin
    return f"{origin()}/open/{key}" if origin() else None


def one(db, user, key):
    """One waiting suggestion of the own assistants, whatever it is about, as its person has to see it."""
    import handover
    from personal import actor
    asked = next((r for r in handover.read(db,user.tenant) if r["id"] == key and r["actor"] == actor(user.subject)),None)
    if asked and not asked["open"]:
        refuse(409,"This was decided already.")
    return handover.shown(db,user.tenant,asked) if asked else whole(db,user.tenant,user.subject,key)[0]


def leads(db, tenant, key, shown, ref):
    """Where a person finds what they just accepted. The page of a CI first, then the device or the contract, at most three."""
    import owned
    if shown["kind"] == "article":
        return [dict(page="Articles",id=ref,name=shown["title"])]
    state = snapshot(db,tenant)
    if shown["kind"] == "care":
        # A library is no CI, it stands beside the people.
        known = [dict(page="Items",id=i["id"],name=i["name"]) for i in shown["items"][:3] if i["id"] in state["item"]]
        return known or [dict(page="Responsibilities",id=None,name="Responsibilities")]
    c = db.execute("SELECT change FROM proposal WHERE tenant=%s AND id=%s",(tenant,key)).fetchone()["change"]
    found = [dict(page="Items",id=k,name=state["item"][k]["name"]) for k in dict.fromkeys([ref,*involved(c)]) if k in state["item"]]
    if c["kind"] == locations.KIND:
        found.insert(0,dict(page="Locations",id=None,name="Locations"))
    everything = owned.records(db,tenant)
    for kind,page in (("asset","Assets"),("contract","Contracts")):
        name = (c.get(kind) or {}).get("name")
        same = [k for k,r in everything.items() if r["type"] == kind and (str(k) == str(c.get("record")) or name and r["name"] == name)]
        if same:
            # Two with one name: the list shows both.
            found.insert(1,dict(page=page,id=str(same[0]) if len(same) == 1 else None,name=everything[same[0]]["name"] if len(same) == 1 else page))
    return found[:3]


class OneDecision(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    outcome: Literal["accepted","rejected"]
    seen: str = Field(min_length=1,max_length=64)
    reason: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")


def decide_shown(connect, user, key, d, card=""):
    """Behind the link, or with the button of a card in a chat (card: the program). Only exactly what was shown."""
    import handover
    with connect() as db:
        shown = one(db,user,key)
    if shown["kind"] == "care":
        return handover.exactly(connect,user,key,d.seen,"yes" if d.outcome == "accepted" else "no",d.reason or card and f"On a card in {card}")
    if card and not simple(shown):
        refuse(409,"This is decided in Rooksaga, where all of it can be read.")
    if d.outcome == "rejected" and not (d.reason or card):
        refuse(422,"Say why, so your assistant does not suggest it again.")
    return settle(connect,user,d.reason or (f"On a card in {card}" if card else "Read and accepted in Rooksaga"),key,d.outcome,d.seen)


def simple(shown):
    """A card is small. It decides only what fits on it, and nothing that needs a second look."""
    return shown["kind"] == "change" and not any(shown.get(k) for k in ("note","same_name","warn","article","long","changed_meanwhile"))


def for_card(shown):
    """The same facts as behind the link, as lines for a card. Of an article only the beginning."""
    rows = [*shown.get("means",[]),("Rule",shown.get("rule")),("Reason",shown.get("reason")),("Evidence",shown.get("evidence")),("Purpose",shown.get("purpose")),("Place",shown.get("place"))]
    for k,v in (shown.get("facts") or {}).items():
        known = attributes.LIST.get(k,{})
        rows.append((known.get("label",k),attributes.readable(v,known)))
    rows += shown.get("rows") or []
    if shown["kind"] == "article":
        text = " ".join(shown["text"].split())
        rows = [("About",", ".join(l["name"] for l in shown["linked_to"])),("Reason",shown["reason"]),("Begins with",text if len(text) <= 240 else text[:240].rstrip()+" …")]
    warn = "A CI with this name exists already. Is it the same?" if shown.get("same_name") else " ".join(shown.get("warn") or [])
    return dict(id=shown["id"],seen=shown["seen"],what=shown.get("what") or (("New text for the rules “" if shown["replaces"] else "New rules for assistants “") if shown["rules"] else "New text for the article “" if shown["replaces"] else "New article “")+shown["title"]+"”",
                rows=[[k,str(v),*more] for k,v,*more in rows if v not in (None,"")],warn=warn)


def register_proposals(app, identity, connect):
    @app.get("/open/{what}")
    def opens(what:Literal["tasks"]|UUID):
        """Says nothing about whether it exists. The application asks for the sign-in and then looks."""
        answer = RedirectResponse("/",303)
        answer.set_cookie(OPENS,str(what),max_age=600,path="/",secure=True,samesite="lax")
        return answer

    @app.get("/waiting/{key}")
    def look_at_one(key:UUID,user=Depends(identity)):
        import articles
        from articles import render
        with connect() as db:
            shown = one(db,user,key)
            row = db.execute("SELECT change FROM proposal WHERE tenant=%s AND id=%s",(user.tenant,key)).fetchone()
            rights = Rights(db,user)
            if shown["kind"] == "care" or shown.get("rules"):
                may = full(user)
            elif shown["kind"] == "article":
                may = manager(user) or rights.write(articles.Article(**kept(whole(db,user.tenant,user.subject,key)[1]),status="draft"))
            else:
                may = may_decide(user,row["change"],rights)
        if shown["kind"] == "article":
            old = shown["replaces"]
            shown |= dict(html=render(shown["text"])[0],replaces=old and dict(title=old["title"],html=render(old["text"])[0]))
        if shown.get("rows") and not may:
            shown |= dict(rows=[],reason=None,evidence=None,article=None)
        if shown.get("article"):
            shown["article"] = dict(title=shown["article"]["title"],html=render(shown["article"]["markdown"])[0])
        return shown | dict(may=may)

    @app.post("/waiting/{key}")
    def decide_one(key:UUID,d:OneDecision,user=Depends(identity)):
        with connect() as db:
            before = one(db,user,key)
        made = decide_shown(connect,user,key,d)
        if d.outcome == "rejected":
            return made
        with connect() as db:
            return made | dict(opens=leads(db,user.tenant,key,before,made.get("ref")))

    @app.get("/decide.js")
    def decide_script(user=Depends(identity)):
        return FileResponse("decide.js",media_type="text/javascript")

    @app.get("/wall.js")
    def wall_script(user=Depends(identity)):
        return FileResponse("wall.js",media_type="text/javascript")

    @app.get("/proposals.js")
    def script(user=Depends(identity)):
        return FileResponse("proposals.js",media_type="text/javascript")

    @app.get("/proposals")
    def show(user=Depends(identity)):
        import cards
        from articles import render
        from shared_graph import latest
        with connect() as db:
            state, records = snapshot(db,user.tenant), latest(db,user.tenant)
            done = db.execute(ROWS+"AND e.proposal IS NOT NULL ORDER BY e.recorded_at DESC LIMIT 50",(user.tenant,)).fetchall()
            rights = Rights(db,user,state)
            def row(r):
                return shown(r) | dict(may=not r["outcome"] and may_decide(user,r["change"],rights))
            def shown(r):
                c = r["change"]
                if pack := PACKS.get(c["kind"]):
                    # A price or a serial number can be in any part of it. So whoever decides reads it, and everybody else only what it is about.
                    boss, text = may_decide(user,c,rights), c.get("article")
                    return dict(id=r["id"],by=r["who"],what=title(state,c),recorded_at=r["recorded_at"],items=[dict(id=k,name=state["item"][k]["name"]) for k in involved(c)[:6]],similar=[],
                                rows=pack.rows(state,c,bool(steward_of(db,user.tenant,r["person"]))) if boss else [],reason=r["reason"] if boss else None,evidence=r["evidence"] if boss else None,rule=rules.said(r["rule"]),
                                article=dict(title=text["title"],html=render(text["markdown"])[0]) if boss and text else None,warn=pack.warnings(db,user.tenant,state,c) if boss and not r["outcome"] else [],
                                changed=not r["outcome"] and base_of(state,c) != r["base"],outcome=r["outcome"],answer=r["answer"] if boss else None,decided_by=r["decided_by"],decided_at=r["decided_at"])
                d = records.get(str(r["delegation"]),{}).get("target","")
                kind,_,ref = d.partition(":")
                return dict(id=r["id"],by=r["who"],what=title(state,c),rows=meant(state,c),reason=r["reason"],evidence=r["evidence"],rule=rules.said(r["rule"]),
                            recorded_at=r["recorded_at"],items=[dict(id=k,name=state["item"][k]["name"]) for k in involved(c)],
                            purpose=c["reason"] if c["kind"] == "item" and not c["ref"] else None,fields=c["fields"],
                            card=cards.wanted(state,c) if c["kind"] == "item" and not c["action"] and not r["outcome"] else None,
                            place=state["place"].get(c["place"],{}).get("name"),part=state.get(kind,{}).get(ref,{}).get("name"),
                            similar=[dict(id=k,name=i["name"]) for k,i in state["item"].items() if c["kind"] == "item" and not c["ref"]
                                     and not retired(state,k) and i["name"].strip().casefold() == c["name"].strip().casefold()],
                            left=[p["text"] for p in leaving.points(db,user.tenant,state,c["ref"])] if c["action"] == "life" and not r["outcome"] and not retired(state,c["ref"]) else [],
                            changed=not r["outcome"] and base_of(state,c) != r["base"],
                            outcome=r["outcome"],answer=r["answer"],decided_by=r["decided_by"],decided_at=r["decided_at"])
            return dict(open=[row(r) for r in waiting(db,user.tenant)],done=[row(r) for r in done],manager=manager(user))

    @app.post("/proposals/{proposal}")
    def decide(proposal:UUID,d:Decision,user=Depends(identity)):
        # What is allowed depends on the suggestion. Who can never decide does not even learn whether there is one.
        if not manager(user) and role(user) != "reviewer":
            refuse(403,"Administrator required")
        return decided(connect,user,proposal,d)
