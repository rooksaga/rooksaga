"""The mail records of each domain: what public DNS has, beside what the mail provider says about it.

Broken mail is silent, and one source alone does not say which side is wrong. So both are asked once a day. Nothing is changed."""
import os
import time

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

import public_names
import subscribed
from apps.kit import digest
from core import clock
from core.attributes import host
from core.dots import readable
from core.inventory import lifecycle, snapshot
from core.rights import role

# What is compared. The name of a DKIM record is only known to the provider.
BOTH = ("mx","spf")
# Before the name of a domain, where the answers of the public name service are kept.
KIND = "mail:"
EVERY = 300
_last = {}


def domains(db, tenant, state):
    """Each mail domain, and the CIs on which it stands: a tool reported it, or a person wrote it there."""
    said = [(r["item"],r["value"]) for r in db.execute("""SELECT DISTINCT ON (item,source,value) item,value,state FROM ci_fact
            WHERE tenant=%s AND attribute='mail_domains' ORDER BY item,source,value,id DESC""",(tenant,)).fetchall() if r["state"] != "gone"]
    said += [(key,item["fields"]["mail_domains"]) for key,item in state["item"].items() if item["fields"].get("mail_domains")]
    found = {}
    for key,text in said:
        if key in state["item"] and lifecycle(state["item"][key]) not in ("retired","archived"):
            for name in map(host,str(text).split(",")):
                if public_names.outside(name) and key not in found.setdefault(name,[]):
                    found[name].append(key)
    return found


def active(db, tenant):
    return bool(public_names.current(db,tenant,public_names.APP)["enabled"])


def compared(db, tenant, state):
    """One row for each domain. missing: public DNS does not have it as it should be. refused: it does, and the provider says that it is not in order."""
    good, last = public_names.answers(db,tenant) if active(db,tenant) else ({},{})
    said, rows = subscribed.says(db,tenant), []
    for name,items in sorted(domains(db,tenant,state).items()):
        seen, word = good.get(KIND+name), said.get(name)
        row = dict(name=name,shown=readable(name),items=items,on=None,stale=False,mx=[],spf=0,dmarc=None,missing=[],refused=[],believed=[],
                   by=word["by"] if word else "",said_on=word["since"] if word else None,says={k:word[k] for k in subscribed.RECORDS} if word else {})
        if seen:
            row.update(seen["body"],on=clock.day_of(seen["recorded_at"]),stale=last[KIND+name]["problem"] != "")
            there = dict(mx=bool(row["mx"]),spf=row["spf"] == 1)
            # What the provider once called in order and does not any more is a task already, in its own words.
            open_ = [k for k in BOTH if not (word and k in word["lost"])]
            row.update(missing=[k for k in open_ if not there[k]],refused=[k for k in open_ if there[k] and word and word[k] is False],
                       believed=[k for k in open_ if not there[k] and word and word[k] is True])
        rows.append(row)
    return rows


def since(db, tenant, name, missing):
    """The day of the first answer without them, after the last one that had them all."""
    first = None
    for r in db.execute("SELECT body,recorded_at FROM name_answer WHERE tenant=%s AND name=%s AND problem='' ORDER BY id DESC LIMIT 400",(tenant,KIND+name)).fetchall():
        if not any({"mx":not r["body"]["mx"],"spf":r["body"]["spf"] != 1}[k] for k in missing):
            break
        first = r["recorded_at"]
    return clock.day_of(first) if first else None


def words(kinds):
    return " and ".join(subscribed.RECORDS[k][0] for k in kinds)


def task(db, tenant, r):
    """What is wrong with one domain, and on which side to begin."""
    it = lambda kinds,one,more:more if len(kinds) > 1 else one
    ask, title = [], f"{r['shown']}: {words(r['missing'])} {it(r['missing'],'is','are')} not in order in public DNS"
    for k in r["missing"]:
        ask.append(f"SPF stands there {r['spf']} times. Only one is allowed, and others ignore them all." if k == "spf" and r["spf"] > 1 else
                   f"{words([k])} is missing. "+subscribed.RECORDS[k][2])
    if r["missing"]:
        ask.append("Put it right where the domain is managed.")
    if r["believed"]:
        ask.append(f"{r['by']} still calls {words(r['believed'])} in order, so it has not looked again.")
    if r["refused"]:
        title = title if r["missing"] else f"{r['shown']}: {r['by']} does not accept {words(r['refused'])}"
        ask.append(f"Public DNS has {words(r['refused'])}, but {r['by']} says that {it(r['refused'],'it is','they are')} not in order. Let it check again there. If it still says no, copy the value that it shows.")
    return dict(key="mailrecords:"+r["name"],version=" ".join([k+"-missing" for k in r["missing"]]+[k+"-refused" for k in r["refused"]]),item=r["items"][0],title=title,
                since=since(db,tenant,r["name"],r["missing"]) if r["missing"] else r["said_on"],ask=" ".join(ask)+" “Check again” on its page looks now.")


def listed(names, most=8):
    return ", ".join(names[:most])+(f" and {len(names)-most} more" if len(names) > most else "")


def forged(key, rows):
    """One task for all domains of a CI that say nothing about forged mail."""
    names, shown = [r["name"] for r in rows], [r["shown"] for r in rows]
    return dict(key="mailrecords:"+key,version=digest(names)[:16],since=None,item=key,more=dict(shown=shown,plain=names),
                title="Nothing says what to do with forged mail",
                ask=f"Anybody can write a mail in the name of {listed(shown)}. The record DMARC tells other mail servers what to do with it, and it is missing. "
                    "Begin with the text “v=DMARC1; p=none” at the name _dmarc, where the domain is managed. It changes nothing for your mail. Once all your own mail passes, “p=reject” stops the forged one.")


def waiting(db, tenant, state):
    from core import cards
    no, found, plain = cards.refused(db,tenant), [], {}
    for r in compared(db,tenant,state):
        key = r["items"][0]
        if (r["missing"] or r["refused"]) and ((t := task(db,tenant,r))["key"],t["version"]) not in no:
            found.append(t)
        if r["dmarc"] == "" and not any(card == "mailrecords:"+key and r["name"] in mark.split() for card,mark in no):
            plain.setdefault(key,[]).append(r)
    return found+[forged(key,rows) for key,rows in plain.items()]


def look(connect, tenant, force=False, ref=None):
    """Once a day for each domain, or now for those of one CI."""
    find = lambda db,tenant,state:[n for n,items in domains(db,tenant,state).items() if ref in (None,*items)]
    return public_names.refresh(connect,tenant,force=force,find=find,look=public_names.SOURCE.mail,kind=KIND)


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    if tenant and time.monotonic()-_last.get(tenant,-EVERY) >= EVERY:
        look(connect,tenant)
        _last[tenant] = time.monotonic()


class Right(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    key: str = Field(min_length=1,max_length=300)
    version: str = Field(min_length=1,max_length=100)


def register(app, identity, connect):
    from core import cards, tasks

    def show(user, ref):
        with connect() as db:
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                raise HTTPException(404,"Unknown CI")
            return dict(on=active(db,user.tenant),may=role(user) != "reader",rows=[r for r in compared(db,user.tenant,state) if ref in r["items"]])

    @app.get("/mail-records/{ref}")
    def read(ref:str,user=Depends(identity)):
        return show(user,ref)

    @app.post("/mail-records/{ref}")
    def again(ref:str,user=Depends(identity)):
        """Asks public DNS and the provider now, so that nobody waits a day for the result of a repair."""
        if not show(user,ref)["rows"]:
            raise HTTPException(404,"No mail domain stands on this CI")
        subscribed.refresh(connect,user.tenant,force=True)
        look(connect,user.tenant,force=True,ref=ref)
        return show(user,ref)

    @app.post("/tasks/mailrecords")
    def leave(r:Right,user=Depends(identity)):
        """It is meant to be so. The person who has the task is not asked again, until something else is wrong or a new domain comes."""
        with connect() as db:
            cards.lock(db,user.tenant)
            t = next((t for t in tasks.waiting(db,user)[0] if (t["key"],t["version"],t["kind"]) == (r.key,r.version,"mailrecords") and t["mine"]),None)
            if not t:
                raise HTTPException(409,"This task changed or is already done. The list shows the current state.")
            some = t.get("shown",())
            said = f"{listed(some,3)} stay{'s' if len(some) == 1 else ''} without DMARC." if some else f"“{t['title']}” is intended."
            return dict(saved=True,answers=[cards.keep(db,user,r.key," ".join(t["plain"]) if some else r.version,"no",said,cards.newest(db,user.tenant))])
