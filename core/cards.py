"""One decision on one card: what is recorded now, what would be saved, and three answers. Accept, change, or no.

A card adds no right and no rule. Accepting goes the same way as before: the source is read again, and only what the
person saw is saved. What an answer wrote is noted, so that it can be taken back as long as nobody worked on it since."""
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core import findings, named, still, words
from apps.kit import digest
from core.appstate import current
from core.rights import manager
from core.providers import APPS, LABELS, ONLY
from core.reconcile import LINK_ONLY, index_inventory

DAYS, SHOWN = 7, 20
STAYS = "This changed in the meantime. Look at it again."
# Between what a person saw and what the source says now.
ELSE = "{} reports something else since this was written. This is how it is now. Look at it and answer again."
GONE = "{} does not report this any more. Read it again under Discovery."


def counted(n, one, many=""):
    return f"{n} {one if n == 1 else many or one+'s'}"


def values(state, key, row):
    """Every attribute that would be different afterwards, as the inventory shows it, and what the source says if that does not win."""
    from core.inventory import agreed, judged
    ref = row["ref"]
    item = state["item"][key] if key else dict(category=row["category"],fields={},observed=None,actor="")
    said = [("Manual",item,key)]+[(state["source"][k]["feed"],state["source"][k],k) for k,link in state["link"].items() if key and link["target"] == key and k != ref]
    old = state["source"].get(ref) if key and row["linked"] == key else None
    new = dict(fields=row["saved"]|row["fields"],observed=None,actor="")
    before = judged(state,item,said+([(old["feed"],old,ref)] if old else []))
    after = judged(state,item,said+[(row["feed"],new,ref)])
    result = []
    for field in sorted(before.keys()|after.keys()):
        now, then = before.get(field,{}).get("value"), after.get(field,{}).get("value")
        told, was = new["fields"].get(field), old["fields"].get(field) if old else None
        told = agreed(field,told) or told
        # Nothing new for a person: it looks the same, and the source says what it said before, or what is recorded.
        if now == then and (told == (agreed(field,was) or was) if old else told == now):
            continue
        result.append(dict(attribute=field,before=now,after=then,**({"reported":told} if told is not None and told != then else {})))
    return result


def of_findings(state, config, provider, connection, name, found, missing=()):
    """A card for each record of one source that waits. state is resolved."""
    from core.inventory import propose, retired
    from core.offers import offers
    # What was left out or taken back before is open again when it waits here.
    free = dict(state,link={k:v for k,v in state["link"].items() if v["target"]})
    rows = [dict(ref=f["ref"],provider=LABELS[provider],instance=connection,source=f["source"],external=f["external"],name=f["name"],
                 fields=dict(f["fields"])) for f in found if f["source"] != "connection"]
    try:
        rows, trouble = {r["ref"]:r for r in propose(free,config,provider,rows,index_inventory(free))}, ""
    except HTTPException as wrong:
        # Such as two fields that are mapped to one attribute. That must not hide the tasks of everybody.
        rows, trouble = {}, wrong.detail
    named.successors(state,list(rows.values()),missing)
    given = offers(free,dict(rows=list(rows.values()),plan={f["ref"]:(f["action"],f["reason"]) for f in found}))
    result = {}
    for f in found:
        ref, row, title = f["ref"], rows.get(f["ref"]), f["name"]
        card = dict(id="finding:"+ref,version=findings.mark([f]),record=title,at=dict(provider=provider,connection=connection,ref=ref),
                    by=name,on=f["changed"],how="",doubt="",says="",values=[],target="",sure=False)
        if f["source"] == "connection":
            result[ref] = card | dict(what="look",question=f"“{title}” is plugged in differently now. Is that right?",says=f["reason"]+".")
            continue
        if not row:
            if trouble:
                result[ref] = card | dict(what="look",question=f"“{title}” cannot be shown yet",says=trouble)
            continue
        reason = f["reason"].rstrip(".?")+("?" if ". Is " in f["reason"] else ".")
        # It was stored by an earlier reading and says by now what is saved already. The next reading closes it.
        if row["unchanged"]:
            continue
        if key := row["linked"]:
            own, rows_ = state["item"][key]["name"], values(state,key,row)
            only_new = all(v["before"] is None and v["after"] is not None for v in rows_)
            stop = retired(state,key) or bool(row["raw"].get("template"))
            if not stop and (other := named.another(state["source"][ref],row)):
                result[ref] = card | dict(what="other",item=key,target="",keeps=own,values=values(state,"",row),lines=[["Name",None,title]],
                    question=f"“{title}” stands where “{own}” was. Is it a new machine?",
                    says=f"It has another {other} than “{own}”. As a new machine it gets its own place in your inventory, and “{own}” stays there without this source.")
                continue
            if not stop and row["renamed"] and named.clean(own) != named.clean(title):
                was, taken = state["source"][ref]["name"], [i["name"] for k,i in state["item"].items() if k != key and named.clean(i["name"]) == named.clean(title) and not retired(state,k)]
                result[ref] = card | dict(what="renamed",version=findings.called(f),item=key,target=key,keeps=own,lines=[["Name",own,title]],values=rows_,
                    # An own name that a person chose is not replaced together with others.
                    sure=named.like(own,was) and not taken,how="Recognised by "+named.recognised(dict(state["source"][ref],fields=row["raw"]),APPS[provider].manifest["discovery"])["by"],
                    question=f"{name} calls “{own}” now “{title}”. Take the new name?",
                    doubt=f"Another CI is called “{title}” already." if taken else "" if named.like(own,was) else f"Until now it was called “{was}” there, and “{own}” here.",
                    says="It is the same thing either way. Its connections and its history stay.")
                continue
            card |= dict(what="look" if stop else "details",item=key,target=key,values=rows_,sure=f["action"] == "refresh",
                         doubt="" if f["action"] == "refresh" else reason,how="Linked to this CI before",
                         question=f"“{own}”: what now?" if stop else f"“{state['source'][ref]['name']}” is called “{title}” now. Still the same?" if row["renamed"] else
                         f"Is “{own}” still the same?" if not rows_ else f"Update “{own}” with {counted(len(rows_),'new detail') if only_new else counted(len(rows_),'change')}?")
            result[ref] = card
            continue
        offer, again = given.get(ref), "You said" in f["reason"]
        card |= dict(category=row["category"],doubt=reason if again else "",matches=[dict(item=k,name=state["item"][k]["name"],why=row["match_reasons"][k]) for k in row["matches"]],
                     own=row["source"] not in LINK_ONLY,how=offer["why"] if offer else "")
        if row["raw"].get("template"):
            card |= dict(what="look",question=f"“{title}” is a template. Leave it out?",says="A template is a pattern for new machines, not a machine itself.")
        elif gone := row.get("successor_of"):
            key, was = row["matches"][0], state["source"][gone]["name"]
            card |= dict(what="moved",target=key,keeps=state["item"][key]["name"],values=values(state,key,row),how="Same "+row["same"],
                         lines=[["Name",state["item"][key]["name"],title]] if named.like(state["item"][key]["name"],was) else [],
                         question=f"Is “{title}” the new name of “{was}”?",
                         says=f"{name} no longer reports “{was}”, and “{title}” has the same {row['same']}. If yes, it stays one CI.")
        elif offer and offer["action"] == "link":
            key = offer["target"]
            card |= dict(what="same",target=key,sure=offer["sure"],values=values(state,key,row),question=f"Is “{title}” your “{state['item'][key]['name']}”?",
                         says=f"If yes, “{state['item'][key]['name']}” keeps its name and gets what {name} knows.")
        elif offer:
            card |= dict(what="new",lines=[[k,None,v] for k,v in (("Class",state["class"].get(row["category"],{}).get("name",row["category"])),("Location",state["place"].get(row["place"],{}).get("name"))) if v],sure=offer["sure"],values=values(state,"",row),question=f"Add “{title}” to your inventory?",
                         says="It is connected and not in your inventory yet." if offer["sure"] else "")
        else:
            card |= dict(what="choose",values=values(state,"",row),question=f"Which CI is “{title}”?",how="",
                         says="More than one CI could be it, or something about the only one does not fit.")
        result[ref] = card
    return result


def of_connections(found):
    result = []
    for c in found:
        said = words.link(c["label"],c["subject_name"],c["target_name"],c["names"])
        result.append(dict(id="connection:"+digest([c["subject"],c["name"],c["target"]])[:24],version=digest([c["subject"],c["name"],c["target"],c["instead_of"]])[:24],
                           what="connection",question=f"“{c['subject_name']}” {c['label']} “{c['target_name']}”. Is that right?",says=c["ask"] if c["lifted"] else " ".join(said),
                           by=c["source"],on=None,how=c["why"],doubt="",values=[],target=c["target"],sure=not c["instead_of"] or bool(c["lifted"]),
                           ends=dict(subject=c["subject"],subject_name=c["subject_name"],name=c["name"],label=c["label"],target=c["target"],target_name=c["target_name"]),
                           instead_of=c["instead_of"],replaces=c["name"] == "runs-on" or bool(c["moves"])))
    return result


def wanted(state, c):
    """What a proposed CI or change of a CI would look like afterwards, in the form of a card."""
    from core.inventory import judged
    old = state["item"].get(c["ref"])
    blank = dict(name=None,category="",place="",reason=None,fields={},observed=None,actor="")
    links = [(state["source"][k]["feed"],state["source"][k],k) for k,link in state["link"].items() if old and link["target"] == c["ref"]]
    now, then = old or blank, dict(old or blank,category=c["category"],fields=c["fields"])
    before, after = (judged(state,i,[("Manual",i,c["ref"]),*links]) if i["category"] else {} for i in (now,then))
    rows = []
    for field in sorted(before.keys()|after.keys()):
        a, b, own = before.get(field,{}).get("value"), after.get(field,{}).get("value"), c["fields"].get(field)
        if a != b or own != now["fields"].get(field):
            rows.append(dict(attribute=field,before=a,after=b,**({"reported":own} if own is not None and own != b else {})))
    name = lambda kind,key:state[kind].get(key,{}).get("name")
    lines = [["Name",now["name"],c["name"]],["Class",name("class",now["category"]),name("class",c["category"])],["Location",name("place",now["place"]),name("place",c["place"])],["Purpose",now["reason"],c["reason"]]]
    return dict(values=rows,lines=[[k,a or None,b or None] for k,a,b in lines if (a or "") != (b or "") and not (k == "Purpose" and old)])


def of_gone(db, tenant, state, key, ref="", by="", missed=0, seen=None, others=0):
    """Is it gone? With the tool that no longer returns it, or without one if a person says so on the page of the CI."""
    mark = seen.isoformat() if seen else "by hand"
    points = [p["text"] for p in still.points(db,tenant,state,key)]
    return dict(id="gone:"+(ref or key),version=digest([mark,points])[:24],mark=mark,what="gone",item=key,question=f"Is “{state['item'][key]['name']}” gone?",
                says="If you retire it, its history and its connections stay, and you can restore it.",by=by,on=seen,
                how=f"Missing in {counted(missed,'reading')} since" if by else "",points=points,values=[],sure=False,
                doubt=f"{others} others are missing from {by} too. Look first whether its connection may still read everything." if others > 1 else "")


def settle_gone(db, user, state, card, yes):
    """Retires the CI, or notes that it is still there. Whoever pressed saw the open points, so they do not stop it."""
    from core.inventory import Change, change
    name = state["item"][card["item"]]["name"]
    if not yes:
        return f"Noted. “{name}” is still there. You are asked again only if it comes back and disappears once more."
    change(db,user,state,Change(revision=state["revision"],kind="item",ref=card["item"],action="life",life="retired",anyway=True,
                                reason=f"{card['by']} no longer returns it" if card["by"] else "Somebody said that it is gone"),None)
    return f"“{name}” is retired. Its history stays."


def refused(db, tenant, undone=False):
    """What a person said no to, exactly as it was reported then. With undone also what was accepted and taken back."""
    return {(r["card"],r["mark"]) for r in db.execute("""SELECT a.card,a.mark FROM task_answer a LEFT JOIN task_answer u ON u.undoes=a.id
        WHERE a.tenant=%s AND (a.answer='no' AND u.id IS NULL OR %s AND a.answer='accept' AND u.id IS NOT NULL)""",(tenant,undone)).fetchall()}


def lately(db, tenant):
    return db.execute("""SELECT a.id,a.said,a.answer,a.actor,a.recorded_at AS at FROM task_answer a LEFT JOIN task_answer u ON u.undoes=a.id
        WHERE a.tenant=%s AND a.answer<>'undone' AND u.id IS NULL AND a.recorded_at>now()-%s*interval '1 day'
        ORDER BY a.id DESC LIMIT %s""",(tenant,DAYS,SHOWN)).fetchall()


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    card: str = Field(max_length=200)
    version: str = Field(max_length=64)
    answer: Literal["accept","no"]
    # What the person changed on the card. Everything else is saved as it was shown.
    values: dict[str,str|int|bool] = Field(default_factory=dict,max_length=80)
    name: str = Field(default="",max_length=255)
    category: str = Field(default="",max_length=128)
    # Another CI than the suggested one. Empty text means something new.
    target: str|None = Field(default=None,max_length=128)
    # Articles that the card named and that the person wants to link.
    articles: list[str] = Field(default_factory=list,max_length=10)


class Replies(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    task: str = Field(min_length=1,max_length=300)
    replies: list[Reply] = Field(min_length=1,max_length=500)


class Back(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    answers: list[int] = Field(min_length=1,max_length=500)


def newest(db, tenant):
    return db.execute("SELECT coalesce(max(revision),0) AS r FROM inventory_revision WHERE tenant=%s",(tenant,)).fetchone()["r"]


def lock(db, tenant, provider=""):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(tenant,))
    if provider:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(tenant,provider))


def keep(db, user, card, mark, answer, text, start, at=None, articles=()):
    """Notes what an answer wrote since this revision, so that it can be taken back."""
    wrote = [[w["kind"],w["ref"],w["r"]] for w in db.execute("""SELECT kind,ref,max(revision) AS r FROM inventory_revision
        WHERE tenant=%s AND revision>%s GROUP BY kind,ref ORDER BY 3""",(user.tenant,start)).fetchall()]
    return db.execute("INSERT INTO task_answer(tenant,card,mark,answer,said,body,actor) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
        (user.tenant,card,mark,answer,text,Jsonb(dict(start=start,wrote=wrote,at=at,articles=list(articles))),user.subject)).fetchone()["id"]


def called(db, user, key, name):
    """The CI takes the name that the source uses now. The old one stays with it as an earlier name."""
    from core.inventory import Change, change, snapshot
    now = snapshot(db,user.tenant)
    item = now["item"][key]
    change(db,user,now,Change(revision=now["revision"],kind="item",ref=key,name=name,category=item["category"],place=item["place"],
                              fields=item["fields"],reason=item["reason"]),None)
    return f"“{item['name']}” is called “{name}” now."


def record(db, user, state, card, row, r):
    """One answer about a record of a source. Returns the sentence for the person."""
    from core.inventory import Change, change, parents, require, snapshot
    name, reason = card["record"], f"As reported by {card['by']}"
    link = lambda action,target="",**more:change(db,user,state,Change(revision=state["revision"],kind="link",provider=card["at"]["provider"],ref=row["ref"],
                                                                       action=action,target=target,reason=reason,**more),row)
    if card["what"] == "renamed":
        link("link",card["item"])
        return called(db,user,card["item"],name) if r.answer == "accept" else f"“{card['keeps']}” keeps its name."
    if r.answer == "no":
        if card.get("item"):
            return f"“{state['item'][card['item']]['name']}” stays as it is."
        link("skip")
        return f"“{name}” is left out. It comes back only if something about it changes."
    require(card["what"] != "look","This one is decided on its own page.")
    if card["what"] == "other":
        require(r.target in (None,"",card["item"]),"Say whether it is a new machine or the same one.")
        if r.target:
            link("link",r.target)
            return f"It is still “{card['keeps']}”."
        link("undo")
        state = snapshot(db,user.tenant)
        change(db,user,state,Change(revision=state["revision"],kind="link",provider=card["at"]["provider"],ref=row["ref"],action="distinct",name=name,reason=reason),row)
        return f"“{name}” is in your inventory. “{card['keeps']}” stays there too. Retire it on its page if it is gone."
    target = card["target"] if r.target is None or card.get("item") else r.target
    require(card["what"] != "choose" or r.target is not None,"Choose which CI it is, or that it is something new.")
    if target:
        link("link",target)
        own = state["item"][target]["name"]
        text = f"“{own}” is updated." if card.get("item") else f"“{name}” is linked to “{own}”."
        if card["what"] == "moved" and target == card["target"]:
            text = called(db,user,target,name) if card["lines"] else f"“{name}” is “{own}”. It is one CI."
    else:
        own = " ".join(r.name.split()) or name
        link("distinct" if row["matches"] else "create",name=own)
        text = f"“{own}” is in your inventory."
    shown = {v["attribute"]:v["after"] if v["after"] is not None else v.get("reported") for v in card["values"]}
    require(r.values.keys() <= shown.keys(),"Change only what the card shows.")
    mine = {k:v for k,v in r.values.items() if v != shown[k]}
    kind = r.category if r.category and not target and r.category != row["category"] else ""
    if mine or kind:
        now = snapshot(db,user.tenant)
        key = target or now["link"][row["ref"]]["target"]
        item = now["item"][key]
        only = ONLY.get(row["provider"])
        require(not kind or not only or kind in now["class"] and only in parents(now["class"],kind),f"Choose {only} or a class below it.")
        change(db,user,now,Change(revision=now["revision"],kind="item",ref=key,name=item["name"],category=kind or item["category"],place=item["place"],
                                  fields=item["fields"]|mine,corrected=sorted(mine),reason=item["reason"] or reason),None)
        if mine:
            text += f" {counted(len(mine),'value')} as you said."
    return text


def register_cards(app, identity, connect):
    from core import dots, texts
    from core.inventory import Change, change, require, resolve, simulate, snapshot, write

    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/cards.js")
    def script(user=Depends(identity)):
        return FileResponse("cards.js",media_type="text/javascript")

    @app.post("/tasks/answer")
    def answer(a:Replies,user=Depends(administrator)):
        """All of the answers or none. Only what the person saw is saved."""
        from core import tasks
        with connect() as db:
            state = snapshot(db,user.tenant)
            task = next((t for t in tasks.waiting(db,user)[0] if t["key"] == a.task and t.get("cards")),None)
            cards = {c["id"]:c for c in task["cards"]} if task else {}
            if len({r.card for r in a.replies}) != len(a.replies) or any(r.card not in cards or cards[r.card]["version"] != r.version for r in a.replies):
                raise HTTPException(409,STAYS)
            at = next((c["at"] for r in a.replies if (c := cards[r.card]).get("at")),None)
            config = at and current(db,user.tenant,at["provider"])
        rows = {}
        # Leaving a CI as it is saves nothing. Keeping its name does: the source is known under the new one from then on.
        reads = lambda r:r.answer == "accept" or not cards[r.card].get("item") or cards[r.card]["what"] == "renamed"
        if any(cards[r.card].get("at") and reads(r) for r in a.replies):
            found = simulate(state,config,at["provider"],at["connection"])
            rows = {r["ref"]:r for r in found["rows"]}
            other = []
            for r in a.replies:
                card = cards[r.card]
                row = rows.get(card["at"]["ref"])
                if reads(r) and (not row or row["name"] != card["record"] or
                        (findings.called if card["what"] == "renamed" else lambda f:findings.mark([f]))(dict(findings.facts(row),ref=row["ref"])) != card["version"]):
                    other.append((card,row))
            if other:
                # Nothing is saved. The card shows from now on what the source says today, so that a person can answer without another reading.
                with connect() as db:
                    findings.renew(db,user.tenant,at["provider"],at["connection"],[row for _,row in other if row],found["plan"])
                raise HTTPException(409,(ELSE if any(row for _,row in other) else GONE).format(LABELS[at["provider"]]))
        ids, said, made = [], [], []
        with connect() as db:
            lock(db,user.tenant,at["provider"] if at else "")
            before = snapshot(db,user.tenant)
            if before["revision"] != state["revision"] or at and current(db,user.tenant,at["provider"])["revision"] != config["revision"]:
                raise HTTPException(409,STAYS)
            resolve(before)
            open_ = {} if at else {(c["subject"],c["name"],c["target"]):c for c in dots.connections(before,dots.stored(db,user.tenant))}
            for r in a.replies:
                card, start, tied = cards[r.card], newest(db,user.tenant), []
                if at:
                    require(set(r.articles) <= {x["id"] for x in card.get("articles",[])},"Link only articles that the card names.")
                    text = record(db,user,before,card,rows.get(card["at"]["ref"]),r)
                    if r.answer == "accept" and not card.get("item"):
                        key = snapshot(db,user.tenant)["link"][card["at"]["ref"]]["target"]
                        made += [] if key in before["item"] else [key]
                        for article in dict.fromkeys(r.articles):
                            if not texts.linked(db,user.tenant,article,key):
                                texts.attach(db,user,article,key,f"Is about “{card['record']}”")
                                tied.append([article,key])
                        if tied:
                            text += f" {counted(len(tied),'article')} linked."
                elif card["what"] == "gone":
                    require(r.target is None and not r.values,"Change only what the card shows.")
                    text = settle_gone(db,user,before,card,r.answer == "accept")
                else:
                    e = card["ends"]
                    pair = open_.get((e["subject"],e["name"],e["target"]))
                    if not pair:
                        raise HTTPException(409,STAYS)
                    other = r.target if r.answer == "accept" and r.target not in (None,e["target"]) else ""
                    dots.settle(db,user,before,pair,r.answer == "accept",other)
                    end = before["item"][other]["name"] if other else e["target_name"]
                    text = f"“{e['subject_name']}” {e['label']} “{end}”." if r.answer == "accept" else f"Noted. “{e['subject_name']}” {e['label']} “{end}” is not suggested again."
                ids.append(keep(db,user,r.card,card.get("mark",r.version),r.answer,text,start,card.get("at"),tied))
                said.append(text)
        return dict(said=said[0] if len(said) == 1 else f"{len(said)} decisions are saved.",answers=ids,made=made)

    @app.post("/tasks/undo")
    def undo(b:Back,user=Depends(administrator)):
        """Puts back what was there before. Refuses if somebody worked on it since, because that would be lost."""
        with connect() as db:
            lock(db,user.tenant)
            rows = db.execute("""SELECT a.*,u.id AS undone FROM task_answer a LEFT JOIN task_answer u ON u.undoes=a.id
                WHERE a.tenant=%s AND a.id=ANY(%s) AND a.answer<>'undone' ORDER BY a.id DESC""",(user.tenant,b.answers)).fetchall()
            if len(rows) != len(set(b.answers)) or any(r["undone"] for r in rows):
                raise HTTPException(409,"This was taken back already.")
            for row in rows:
                body, state = row["body"], snapshot(db,user.tenant)
                last = {(w["kind"],w["ref"]):w for w in db.execute("""SELECT DISTINCT ON (kind,ref) kind,ref,revision,body FROM inventory_revision
                    WHERE tenant=%s AND (kind,ref) IN (SELECT x->>0,x->>1 FROM jsonb_array_elements(%s) x) ORDER BY kind,ref,revision DESC""",(user.tenant,Jsonb(body["wrote"]))).fetchall()}
                was = {(w["kind"],w["ref"]):w["body"] for w in db.execute("""SELECT DISTINCT ON (kind,ref) kind,ref,body FROM inventory_revision
                    WHERE tenant=%s AND revision<=%s AND (kind,ref) IN (SELECT x->>0,x->>1 FROM jsonb_array_elements(%s) x) ORDER BY kind,ref,revision DESC""",
                    (user.tenant,body["start"],Jsonb(body["wrote"]))).fetchall()}
                if any(last[kind,ref]["revision"] != revision for kind,ref,revision in body["wrote"]):
                    raise HTTPException(409,f"This was changed since, so it cannot be taken back here: {row['said']} Change it on the page of the CI.")
                for article,ref in body.get("articles",[]):
                    texts.detach(db,user,article,ref,"Taken back: "+row["said"])
                # What leads to a new CI goes first, so that only what others built on it can stop this.
                for kind,ref,_ in sorted(body["wrote"],key=lambda w:w[0] == "item"):
                    if kind == "item":
                        state = snapshot(db,user.tenant)
                    now, old = last[kind,ref]["body"], was.get((kind,ref))
                    if old is not None:
                        write(db,user,kind,ref,old)
                    elif kind == "link":
                        write(db,user,kind,ref,dict(target="",action="undo",reason="Taken back"))
                    elif kind == "relation":
                        write(db,user,kind,ref,{k:v for k,v in now.items() if k != "refused"}|dict(active=False,reason="Taken back"))
                    elif kind == "item":
                        # Somebody may have built on it: then it is retired on its page, where the open points are shown.
                        if any(e["active"] and ref in (e["subject"],e["target"]) for e in state["relation"].values()) or any(
                                k != (body["at"] or {}).get("ref") and link["target"] == ref for k,link in state["link"].items()) or [p for p in still.points(db,user.tenant,state,ref) if p.get("page")]:
                            raise HTTPException(409,f"“{now['name']}” is used already. Retire it on its page instead.")
                        write(db,user,kind,ref,dict(now,withdrawn=True,life=dict(state="retired",reason="Added and taken back")))
                if body["at"]:
                    findings.again(db,user.tenant,body["at"],row["mark"])
                db.execute("INSERT INTO task_answer(tenant,card,mark,answer,said,body,undoes,actor) VALUES (%s,%s,%s,'undone',%s,'{}',%s,%s)",
                           (user.tenant,row["card"],row["mark"],row["said"],row["id"],user.subject))
        return dict(said="Taken back. It is as before."+(" The proposal itself stays decided." if any(r["card"].startswith("proposal:") for r in rows) else ""))
