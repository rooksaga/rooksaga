"""Offline repository fixtures, read-only route checks and content isolation."""
import base64
import json
import os
import tempfile
from uuid import uuid4
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient

tenant,login,secret=[uuid4().hex for _ in range(3)]
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=n if n!="guide" else "administrator") for n in ("guide","reader","reviewer")}))
from api import app
from apps import ansible

client=TestClient(app)
client.auth=("guide",login)
route="/apps/ansible/"
commit="a"*40
blob="b"*40
path="sky/playbook.yml"
content="- hosts: all\n  tasks:\n    - debug:\n        msg: "+secret+"\n"
real=httpx.Client
malformed=None


def handle(request):
    assert request.method=="GET"
    assert request.url.host==("api.github.com" if github else "forge.invalid")
    if anonymous:
        assert "authorization" not in request.headers
    else:
        assert request.headers.get("authorization")==("Bearer " if github else "token ")+secret
    url=request.url.path
    prefix=("/repos/" if github else "/api/v1/repos/")+"club/astronomy"
    if malformed=="login":
        return httpx.Response(302,headers={"Location":"https://login.invalid/auth/login?next="+secret})
    if malformed=="html":
        return httpx.Response(200,headers={"Content-Type":"text/html; charset=utf-8"},text=secret)
    if url==prefix+missing:
        return httpx.Response(404,text=secret)
    if url==prefix:
        return httpx.Response(200,json={"default_branch":default_branch})
    assert url.startswith(prefix+"/")
    if url.endswith(("/branches/main","/branches/stargazing")):
        return httpx.Response(200,json={"commit":{"sha" if github else "id":commit}})
    if url.endswith("/git/trees/"+commit):
        if malformed=="tree":
            return httpx.Response(200,json=[])
        rows=[dict(path=x,type="blob",mode="100644",sha=blob) for x in
              [path,"sky/vars/main.yml","elsewhere/main.yml","sky/secrets.yml","sky/mysecrets.yml","sky/apiSecret.yml","sky/vault.yaml","sky/script.sh"]]
        rows.append(dict(path="sky/sym.yml",type="blob",mode="120000",sha=blob))
        return httpx.Response(200,json=dict(tree=rows))
    assert url.endswith("/git/blobs/"+blob)
    if malformed:
        return httpx.Response(200,json=dict(encoding="base64",sha=blob,content=None if malformed=="null" else []))
    return httpx.Response(200,json=dict(encoding="base64",sha=blob,content=base64.b64encode(content.encode()).decode()))


def call(action,body=None,status=200):
    response=client.get(route+action) if body is None else client.post(route+action,headers={"X-Rooksaga":"1"},json=body)
    assert response.status_code==status,(action,response.status_code)
    assert secret not in response.text
    return response.json()


def appinfo():
    r=client.get("/apps")
    assert secret not in r.text
    return next(row for row in r.json()["apps"] if row["id"]=="ansible")


with tempfile.TemporaryDirectory() as private, patch.dict(os.environ,ANSIBLE_PRIVATE_DIR=private), \
        patch("httpx.Client",side_effect=lambda **kw:real(transport=httpx.MockTransport(handle),**kw)):
    for github in (False,True):
        anonymous=False
        default_branch="stargazing"
        call("install",dict(revision=appinfo()["revision"]))
        host="github.com" if github else "forge.invalid"
        request=dict(repository=f"https://{host}/club/astronomy.git",branch="main",folder="sky",token=secret,
                     provider="github" if github else "forgejo",revision=appinfo()["revision"])
        call("connect",dict(request,repository="http://forge.invalid/club/astronomy"),422)
        call("connect",dict(request,folder="../other"),422)
        for missing,stage in [("", "repository"),("/branches/main","branch"),("/git/trees/"+commit,"file list")]:
            error=call("connect",dict(request,branch="" if not missing else "main"),502)
            assert "404 during "+stage+" lookup" in error["detail"] and not ansible.ready()
        missing="/unused"
        for malformed in ("html","login"):
            error=call("connect",dict(request,branch=""),502)
            assert "Authentik" in error["detail"] and not ansible.ready()
        malformed=None
        default_branch="../invalid"
        call("connect",dict(request,branch=""),422)
        assert not ansible.ready()
        default_branch="stargazing"
        call("connect",dict(request,branch=""))
        assert appinfo()["branch"]=="stargazing"
        revision=appinfo()["revision"]
        url="files?revision="+str(revision)
        assert call(url)["files"]==[path]
        file=url+"&path="+path+"&commit="+commit
        missing="/git/blobs/"+blob
        assert "404 during file lookup" in call(file,status=502)["detail"]
        missing="/unused"
        assert call(file)["summary"]["Tasks"]==1
        for malformed in ("tree","null","list"):
            call(file,status=422)
        malformed=None
        call(url+"&path=sky/vars/main.yml&commit="+commit,status=422)
        call(url+"&path="+path+"&commit="+blob,status=409)
        for name in ("reader","reviewer"):
            client.auth=(name,login)
            call(url,status=403)
            call("connect",request,403)
            assert "repository" not in appinfo()
        client.auth=("guide",login)
        call("disable",dict(revision=revision))
        call(url,status=409)
        call("remove",dict(revision=appinfo()["revision"]))
        assert not ansible.ready()
        anonymous=True
        call("install",dict(revision=appinfo()["revision"]))
        public=dict(request,token="",revision=appinfo()["revision"])
        missing=""
        assert "private repository" in call("connect",dict(public,branch=""),502)["detail"]
        missing="/unused"
        call("connect",public)
        assert appinfo()["branch"]=="main"
        call("remove",dict(revision=appinfo()["revision"]))
assert ansible.summarize("hosts","[telescopes]\nmoon\n")["Host entries"]==1
assert ansible.summarize("hosts.yml","all:\n  hosts:\n    moon: {}")["Host entries"]==1
for source in ["!custom test","a: &a [1]\nb: *a"]:
    try:
        ansible.summarize("file.yml",source)
        raise AssertionError()
    except ValueError:
        pass
print("PASS read-only GitHub and Forgejo inspection")

# Bound the regression test itself in case the parser stops enforcing depth.
import signal
signal.alarm(5)
try:
    for source in ("["*20000 + "]"*20000, "["*100000, "{x: "*1000 + "1" + "}"*1000):
        try:
            ansible.summarize("sky.yml",source)
        except ValueError:
            continue
        raise AssertionError("Deep collection was accepted")
finally:
    signal.alarm(0)
print("PASS YAML nesting limit")
