"""Refused sign-ins of an invented observatory: each kind is written down, never what was entered, and a flood stays small.
And what a browser may run on a page."""
import base64
import hashlib
import json
import os
import re
import time
from unittest.mock import patch
from uuid import uuid4

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
from fastapi.testclient import TestClient
import jwt

import agents
from core import refused
from api import app, connect

client = TestClient(app,base_url="https://dome.example.org",follow_redirects=False)
guide, visitor = ("guide",login), ("visitor",login)


def rows():
    with connect() as db:
        return [r["settings"] for r in db.execute("SELECT settings FROM integration_event WHERE tenant=%s AND app_id='refused' ORDER BY id",(tenant,))]


def shown():
    return client.get("/auth/refused",auth=guide).json()["refused"]


# Asking without any password is how a browser begins. It is no try.
assert client.get("/").status_code == 401 and client.post("/mcp").status_code in (401,404) and rows() == []
assert client.get("/auth/refused").status_code == 401 and client.get("/auth/refused",auth=visitor).status_code == 403

# One moment for all, so that ten minutes do not end in between.
with patch.object(refused.time,"time",lambda at=time.time():at):
    for _ in range(12):
        assert client.get("/",auth=("guide","My-Secret-Word")).status_code == 401
    assert client.get("/",auth=("My-Secret-Word","x")).status_code == 401
    assert [(r["way"],r["who"],r["tries"]) for r in rows()] == [("account","guide",1),("account","guide",10),("account","",1)], rows()
    assert client.post("/emergency",content="code="+"x"*43).status_code == 403
    for _ in range(1000):
        refused.note(connect,"assistant",tenant)
    assert [r["tries"] for r in rows() if r["way"] == "assistant"] == [1,10,100,1000]
found = shown()
assert {(r["way"],r["who"]):r["tries"] for r in found} == {("account","guide"):10,("account",""):1,("emergency",""):1,("assistant",""):1000}, found
assert all(r["says"] for r in found) and "My-Secret-Word" not in json.dumps(rows())+json.dumps(found)
# Many at once are shown to administrators on every page, and to nobody else.
assert client.get("/auth/me",auth=guide).json()["refused"] and "refused" not in client.get("/auth/me",auth=visitor).json()

# Whoever is refused gets the same answer if it cannot be written down.
def broken():
    raise RuntimeError("no database")
refused.note(broken,"provider",tenant)

# An access that ran out is renewed by its program every hour. That is no try. A key that nobody knows is one.
assert not agents.over(connect,"oma_unknown") and not agents.over(connect,"omp_unknown") and not agents.over(connect,"nonsense")
signed = lambda ends:jwt.encode({"exp":int(time.time())+ends},"k"*32,algorithm="HS256")
assert agents.over(connect,signed(-60)) and not agents.over(connect,signed(60))

# The pages: every part that stands in them is named, nothing else may run, and every answer says so.
page = client.get("/",auth=guide)
rules = page.headers["content-security-policy"]
parts = dict(p.split(" ",1) for p in rules.split("; "))
inline = re.findall(r"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script>",page.text,re.S)
assert len(inline) == 2
for text in inline:
    assert "'sha256-"+base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()+"'" in parts["script-src"]
assert "unsafe" not in rules and "http" not in rules and "*" not in rules, rules
assert parts["default-src"] == parts["frame-ancestors"] == parts["base-uri"] == "'none'" and parts["connect-src"] == "'self'"
for path in ("/look.css","/emergency","/health","/auth/me"):
    answer = client.get(path,auth=guide)
    assert answer.headers["content-security-policy"] == rules and answer.headers["x-content-type-options"] == "nosniff", path
style = re.search(r"<style>(.*?)</style>",client.get("/emergency").text,re.S)[1]
assert base64.b64encode(hashlib.sha256(style.encode()).digest()).decode() in parts["style-src"]
print("PASS refused sign-ins and what a page may run")
