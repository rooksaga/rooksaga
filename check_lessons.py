"""An invented garden club writes its own version of a lesson. The original stays, and an update is noticed."""
import copy
import json
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Altair="reader",Guest="guest").items()}))
from core import groups
import lessons
from api import app

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def lesson(by="Robin"):
    return next(l for l in call("GET","/knowledge",by=by)["lessons"] if l["id"] == KEY)


def save(l, code=200, by="Altair", **v):
    return call("POST","/knowledge/lessons/"+l["id"],dict(revision=l["revision"],original=l["original"],**v),code,by)


KEY = lessons.LESSONS[0]["id"]
first = lesson(); text = dict(title="Who waters?",intro="Ours <b>",sections=[dict(title="Who",text="Ask Robin")])
chair, robin, altair = (call("GET","/auth/me",by=n)["person"]["id"] for n in ("chair","Robin","Altair"))

# After an installation nobody can change a lesson, administrators included.
ready = next(k for k,g in groups.READY.items() if g["purposes"] == ["lessons"])
for who in ("chair","Robin","Altair","Guest"):
    save(first,403,who,**text)
assert not first["editor"] and first["own"] is None and first["revision"] == 0

# The group decides, not the role. A reader in it can, an administrator outside it cannot.
group = call("GET","/knowledge/articles")["directory"][ready]; assert group["name"] == "Rooksaga library editors" and not group["members"]
call("POST","/directory",dict(id=ready,revision=0,kind="group",name="Lesson friends",purposes=["lessons"],members=[altair]))
mine = lesson("Altair"); assert mine["editor"] and not lesson("chair")["editor"]; save(first,403,"chair",**text)
save(dict(first,id="none"),404,**text); save(first,422); save(first,422,title="x",intro="y",sections=[]); save(first,409,own=False); save(dict(first,revision=4),409,**text); save(dict(first,original="x"),409,**text)
save(first,**text); own = lesson("Robin")
assert own["title"] == "Who waters?" and own["sections"] == [["Who","Ask Robin"]] and own["own"]["original"]["title"] == first["title"] and not own["own"]["changed"]
assert sum(bool(l["own"]) for l in call("GET","/knowledge")["lessons"]) == 1; save(first,409,**text)


def tasks(by):
    return [t for t in call("GET","/tasks",by=by)["tasks"] if t["kind"] == "lesson" and t["mine"]]


# An update changes the original. The own version stays, and the group compares both.
assert not tasks("Altair")
after = copy.deepcopy(lessons.LESSONS); after[0]["intro"] = "New words from the makers"
with patch.object(lessons,"LESSONS",after), patch.object(lessons,"KNOWN",{l["id"]:l for l in after}):
    now = lesson("Altair"); assert now["title"] == "Who waters?" and now["own"]["changed"] and now["own"]["original"]["intro"] == "New words from the makers"
    t, = tasks("Altair"); assert t["lesson"] == KEY and "Lesson friends" in t["why"] and not tasks("Robin")
    save(dict(now,original=first["original"]),409,**text)
    save(now,**text); assert not tasks("Altair") and not lesson("Altair")["own"]["changed"]
    # Nobody in the group: read only again, and the own version stays until somebody goes back.
    call("POST","/directory",dict(id=ready,revision=1,kind="group",name="Lesson friends",purposes=["lessons"],members=[]))
    save(lesson("Altair"),403,**text); assert lesson("Altair")["title"] == "Who waters?"
    call("POST","/directory",dict(id=ready,revision=2,kind="group",name="Lesson friends",purposes=["lessons"],members=[robin]))
    save(lesson("Robin"),by="Robin",own=False); back = lesson("Robin"); assert back["own"] is None and back["title"] == first["title"] and back["intro"] == "New words from the makers"

# Each app brings its own article. Without the folder of an app, its article is gone and the rest stays.
library = call("GET","/knowledge")["lessons"]; guides = {p.parent.name:json.loads(p.read_text()) for p in Path("apps").glob("*/guide.json")}
brought = [l for l in library if l["id"].startswith("connect-") and l["id"][8:] in guides]; assert len(brought) == len(guides) >= 12 and all(l["apps"] == [l["id"][8:]] and l["topic"] == lessons.TOPIC for l in brought)
topics = [l["topic"] for l in library]; assert [t for n,t in enumerate(topics) if t != (topics[n-1] if n else "")] == list(dict.fromkeys(topics)), "a topic stands twice"
with patch.dict(lessons.REGISTRY): del lessons.REGISTRY["authentik"]; less = lessons.library()
assert {l["id"] for l in library}-{l["id"] for l in less} == {"connect-authentik"}
# A command stands apart and keeps its form. Lines are things to do, one after the other.
px = next(l for l in library if l["id"] == "connect-proxmox"); first_ = px["sections"][0][1]; assert first_.startswith("Open a shell") and "\n\n  (\n    set -e\n" in first_
plain = lessons.markdown(px); assert "```\n(\n  set -e\n" in plain and "\n- It makes the user" in plain and "## Keep the secret" in plain
print("PASS lessons keep their original, and only their editors write beside it")
