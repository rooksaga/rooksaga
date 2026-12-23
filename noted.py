"""What an agent observed. It is evidence with a time and an origin, and changes no reviewed fact.

A guess is no observation. It belongs into a proposal, where a person decides."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from attributes import LIST, TYPES

PER_CALL, PER_DAY = 20, 200


def refuse(status, text):
    raise HTTPException(status,text)


def add(connect, caller, observations):
    """Each one: item, what was seen, where, when, and optionally the attribute and value it is about."""
    from inventory import snapshot
    if not 1 <= len(observations) <= PER_CALL:
        refuse(422,f"Send 1 to {PER_CALL} observations at once.")
    source = "agent:"+caller.agent
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(caller.tenant,source))
        items, now = snapshot(db,caller.tenant)["item"], datetime.now(timezone.utc)
        rows = []
        for n,o in enumerate(observations,1):
            if set(o)-{"item","saw","where","at","attribute","value"} or not all(isinstance(v,str) for k,v in o.items() if k != "value"):
                refuse(422,f"Observation {n}: use item, saw, where, at, and optionally attribute with value.")
            saw, where = o.get("saw","").strip(), o.get("where","").strip()
            if o.get("item") not in items:
                refuse(422,f"Observation {n}: use an item ID from search.")
            if not saw or not where or len(saw) > 1000 or len(where) > 300 or "\0" in json.dumps(o):
                refuse(422,f"Observation {n}: say what you saw, and where you saw it.")
            try:
                at = datetime.fromisoformat(o.get("at",""))
                if at.tzinfo is None or not now-timedelta(days=366) < at < now+timedelta(minutes=5):
                    raise ValueError()
            except ValueError:
                refuse(422,f"Observation {n}: give the time with its zone, such as 2026-01-31T14:00:00+01:00. It cannot be in the future.")
            row = dict(service_id=o["item"],name=items[o["item"]]["name"],saw=saw,where=where,at=at.astimezone(timezone.utc).isoformat())
            if o.get("attribute"):
                kind = LIST.get(o["attribute"])
                if not kind or type(o.get("value")) is not TYPES[kind["type"]] or len(str(o["value"])) > 512:
                    refuse(422,f"Observation {n}: this is not an agreed attribute, or the value has the wrong form.")
                row.update(attribute=o["attribute"],value=o["value"])
            elif "value" in o:
                refuse(422,f"Observation {n}: name the attribute that the value belongs to.")
            rows.append(row)
        kept = db.execute("SELECT count(*) AS n FROM sighting WHERE tenant=%s AND source=%s AND id IN (SELECT s.id FROM sighting s JOIN collection c USING(tenant,source,batch) WHERE c.received_at>now()-interval '1 day')",
                          (caller.tenant,source)).fetchone()["n"]
        added = 0
        for row in rows:
            said = json.dumps(row,sort_keys=True)
            batch = hashlib.sha256(said.encode()).hexdigest()
            if not db.execute("INSERT INTO collection(tenant,source,batch,payload) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                              (caller.tenant,source,batch,said)).rowcount:
                continue
            if kept+added >= PER_DAY:
                refuse(429,"That is a lot for one day. Nothing was stored. Send only what matters.")
            db.execute("INSERT INTO sighting(tenant,source,batch,external_id,observation) VALUES (%s,%s,%s,%s,%s)",
                       (caller.tenant,source,batch,row["service_id"],Jsonb(row)))
            added += 1
    return dict(added=added,known_already=len(rows)-added,note="Stored as evidence. No fact changed. If it means that a record is wrong, propose the change.")


def about(db, tenant):
    """The latest observation per item, attribute and agent, for the comparison with reviewed facts."""
    found = {}
    for r in db.execute("""SELECT s.source,s.observation,c.received_at FROM sighting s JOIN collection c USING(tenant,source,batch)
            WHERE s.tenant=%s AND s.source LIKE 'agent:%%' AND s.observation ? 'attribute' ORDER BY s.observation->>'at',s.id""",(tenant,)):
        o = r["observation"]
        found[(o["service_id"],o["attribute"],r["source"])] = dict(value=o["value"],at=datetime.fromisoformat(o["at"]),where=o["where"])
    result = {}
    for (item,field,_),o in found.items():
        result.setdefault((item,field),[]).append(o)
    return result
