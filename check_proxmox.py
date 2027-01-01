"""Synthetic observatory inventory and in-memory Proxmox API only."""
import json
import os
import re
import tempfile
from uuid import uuid4
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient

tenant,login,secret=[uuid4().hex for _ in range(3)]
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role="reviewer") for n in ("guide","reader")}))
from api import app, connect
from apps import proxmox
from core import reconcile

client=TestClient(app)
client.auth=("guide",login)


def post(url,data,status=200):
    response=client.post(url,headers={"X-Rooksaga":"1"},json=data)
    assert response.status_code==status,(url,status,response.status_code)
    assert secret not in response.text
    return response.json()


def clusters():
    return [f["connection"] for f in state()["feeders"] if f["provider"]=="proxmox" and f["ready"]]


def state():
    return client.get("/inventory").json()


def store():
    result=client.get("/apps")
    assert secret not in result.text
    return next(row for row in result.json()["apps"] if row["id"]=="proxmox")


def save(kind,status=200,**fields):
    return post("/inventory",dict(revision=state()["revision"],kind=kind,**fields),status).get("ref")


url="/apps/proxmox/"
scan="/inventory/discover?provider=proxmox"
resources=[dict(type="node",node="sky",maxcpu=16,status="online"),
           dict(type="qemu",node="sky",name="Moon",vmid=112,maxcpu=4,maxmem=1024,status="running",description="excluded"),
           dict(type="lxc",node="sky",name="Calendar",vmid=113,maxcpu=2,status="running"),
           *[dict(type="storage",node=n,storage="starlight",shared=1,maxdisk=2048) for n in ("sky","stars")]]
cfg=dict(cluster="club",endpoint="https://sky.invalid:8006",token_id="reader@pve!scope",secret=secret)
seen=[]
other=uuid4().hex
harbor_down=[]
wires={}
# Same node name and the same VM ID as in the first cluster, but different machines.
harbor=[dict(type="node",node="sky",maxcpu=8,status="online"),
        dict(type="qemu",node="sky",name="Lighthouse",vmid=112,maxcpu=2)]


def handle(request):
    if request.url.host=="harbor.invalid":
        assert request.headers.get("authorization")=="PVEAPIToken=reader@pve!harbor="+other
        if harbor_down:
            raise httpx.ConnectError("down")
        if not request.url.path.endswith("/resources"):
            return httpx.Response(595)
        return httpx.Response(200,json={"data":harbor})
    assert request.headers.get("authorization")=="PVEAPIToken="+cfg["token_id"]+"="+secret
    path=str(request.url).removeprefix(cfg["endpoint"]+"/api2/json/")
    assert request.method=="GET"
    if path!="cluster/resources":
        assert re.fullmatch(r"nodes/(sky|stars)/(network|version|(qemu|lxc)/[0-9]+/config)",path),path
        said=wires.get(path,403)
        return httpx.Response(said) if isinstance(said,int) else httpx.Response(200,json={"data":said})
    seen.append(True)
    return httpx.Response(200,json={"data":resources})


real=httpx.Client
with tempfile.TemporaryDirectory() as private, patch.dict(os.environ,PROXMOX_PRIVATE_DIR=private), \
        patch("httpx.Client",side_effect=lambda **kw:real(transport=httpx.MockTransport(handle),**kw)):
    post(url+"install",dict(revision=0))
    request=dict(cfg,revision=store()["revision"])
    for endpoint in ("http://sky.invalid","https://sky.invalid/path","https://user@sky.invalid"):
        post(url+"connect",dict(request,endpoint=endpoint),422)
    assert not seen
    with patch("apps.proxmox.resources",return_value=[]):
        post(url+"connect",request,502)
    for code,words in ((401,"does not accept the sign-in"),(403,"accepts the sign-in, but it may not read")):
        with patch("apps.proxmox.resources",side_effect=httpx.HTTPStatusError("no",request=httpx.Request("GET","https://x.invalid"),response=httpx.Response(code))):
            assert words in post(url+"connect",request,502)["detail"] and words in json.load(open("apps/proxmox/guide.json"))["solves"]
    assert not proxmox.ready()
    post(url+"connect",request)
    assert store()["enabled"] and proxmox.key_path().stat().st_mode & 0o077==0
    # What it can say about backups is asked at once, and not an hour later.
    with connect() as db:
        assert [db.execute(f"SELECT count(*) AS n FROM {t} WHERE tenant=%s",(tenant,)).fetchone()["n"] for t in ("copy_job_seen","copy_run_seen")]==[1,1]
    client.auth=("reader",login)
    post(scan,{},403)
    post(url+"connect",request,403)
    assert "connections" not in store() and clusters()==[]
    client.auth=("guide",login)
    guest=save("item",name="moon.club.invalid",category="Virtual machine",reason="Display sky",
               fields=dict(cpu_count=1,address="192.0.2.4"))
    # Accept the first records as an older build did, with state inside the proof.
    older=patch.dict(reconcile.STATE,clear=True)
    older.start()
    before=state()["revision"]
    rows=post(scan,{})["rows"]
    assert state()["revision"]==before and len(rows)==4 and "excluded" not in str(rows)
    assert rows[-1]["fields"]["storage_nodes"]=="sky, stars"
    vm=rows[1]
    assert vm["matches"]==[guest] and vm["priorities"]["cpu_count"]=="Proxmox"
    def accept(row,action="link",status=200):
        return save("link",status,ref=row["ref"],action=action,provider="proxmox",proof=row["proof"],
                    target=guest,reason="Checked telescope schedule")
    accept(vm,"create",422)
    accept(vm)
    assert post(scan,{})["rows"][1]["unchanged"]
    accept(vm,status=409)
    accept(rows[2],status=422)
    values=state()["item"][guest]["resolved"]
    assert values["cpu_count"]["value"]==4 and values["cpu_count"]["conflict"]
    assert values["address"]["priority"]=="Manual"
    save("policy",name="cpu_count",category="Virtual machine",target="Manual")
    assert state()["item"][guest]["resolved"]["cpu_count"]["value"]==1
    accept(rows[0],"create")
    older.stop()
    on=post(scan,{})
    assert on["placements"][0]["guest"]==guest and all(r["unchanged"] for r in on["rows"][:2])
    assert state()["source"][vm["ref"]]["proof"]!=on["rows"][1]["proof"]
    # Switching machines off is no review work and keeps the placement suggestion.
    resources[0].update(status="offline")
    resources[1].update(status="stopped")
    before=state()["revision"]
    off=post(scan,{})
    assert off["placements"]==on["placements"] and off["batch"]==on["batch"]
    assert off["plan"]==on["plan"] and all(off["plan"][r["ref"]][0]=="unchanged" for r in off["rows"][:2])
    assert off["rows"][1]["state"]=={"power_state":"stopped"} and off["rows"][1]["saved"]=={"power_state":"running"}
    assert state()["revision"]==before
    accept(off["rows"][1],status=409)
    # A move or a rename while switched off still asks for review.
    for change in (dict(node="stars"),dict(name="Half moon")):
        original=dict(resources[1])
        resources[1].update(change)
        result=post(scan,{})
        assert not result["rows"][1]["unchanged"] and result["plan"][vm["ref"]][0]=="review"
        resources[1]=original
    resources[0].update(status="online")
    resources[1].update(status="running")
    resources[1].update(node="stars")
    updated=post(scan,{})["rows"][1]
    assert updated["ref"]==vm["ref"] and updated["linked"]==guest and not updated["unchanged"]
    resources[1].update(name="Blue moon")
    accept(updated,status=409)
    renamed=post(scan,{})["rows"][1]
    assert renamed["renamed"]
    accept(renamed)
    assert len(state()["item"])==2 and not post(scan,{})["placements"]
    apply="/inventory/apply-discovery"
    batch=dict(provider="proxmox",proof=post(scan,{})["batch"],reason="Review club calendar")
    client.auth=("reader",login)
    post(apply,batch,403)
    client.auth=("guide",login)
    resources[2].update(maxcpu=3)
    post(apply,batch,409)
    batch.update(proof=post(scan,{})["batch"])
    assert post(apply,batch)["applied"]==1
    post(apply,batch,409)
    resources[2].update(maxcpu=4)
    assert post(apply,dict(batch,proof=post(scan,{})["batch"]))["applied"]==1
    assert len(state()["item"])==3
    # New details of a CI that is known: one card says what changes, and one answer takes it over. Only what the person saw, and nothing else.
    told=lambda:[t for t in client.get("/tasks").json()["tasks"] if t["key"].startswith("details:")]
    resources[2].update(maxcpu=6); post(scan,{}); task,=told(); card,=task["cards"]
    assert card["values"]==[dict(attribute="cpu_count",before=4,after=6)] and "with 1 change?" in task["title"] and "same as before" in task["ask"],task
    say=lambda **more:dict(task=task["key"],replies=[dict(card=card["id"],version=card["version"],answer="accept",**more)]); answer="/tasks/answer"
    client.auth=("reader",login); post(answer,say(),403); client.auth=("guide",login)
    resources[2].update(maxcpu=8); post(answer,say(),409); assert len(state()["item"])==3
    post(scan,{}); post(answer,say(),409); task,=told(); card,=task["cards"]
    assert post(answer,say())["said"].endswith("is updated.") and not told() and post(scan,{})["rows"][2]["unchanged"]
    post(answer,say(),409); resources[2].update(maxcpu=4); assert post(apply,dict(batch,proof=post(scan,{})["batch"]))["applied"]==1
    # A second cluster next to the first one.
    second=dict(cluster="harbor",endpoint="https://harbor.invalid:8006",token_id="reader@pve!harbor",secret=other)
    def link(body,status=200):
        answer=post(url+"connect",dict(body,revision=store()["revision"]),status)
        assert other not in str(answer)
        return answer
    link(cfg,409)
    link(dict(second,cluster="club"),409)
    link(dict(second,endpoint=cfg["endpoint"].replace("sky","SKY")),409)
    link(dict(second,replace=True),409)
    link(dict(second,replace="yes"),422)
    before=post(scan,{})
    client.auth=("reader",login)
    post(url+"connection",dict(action="disconnect",cluster="club",revision=1),403)
    client.auth=("guide",login)
    link(second)
    assert [c["cluster"] for c in store()["connections"]]==["club","harbor"]==clusters()
    assert other not in str(store()) and proxmox.key_path().stat().st_mode & 0o077==0
    post(scan,{},422)
    post(scan+"&connection=moon",{},422)
    post("/inventory/discover?provider=node64&connection=club",{},422)
    club=post(scan+"&connection=club",{})
    assert [(r["ref"],r["linked"],r["unchanged"]) for r in club["rows"]]==[
        (r["ref"],r["linked"],r["unchanged"]) for r in before["rows"]]
    far=post(scan+"&connection=harbor",{})
    assert len(far["rows"])==2 and not {r["ref"] for r in far["rows"]}&{r["ref"] for r in club["rows"]}
    ship=next(r for r in far["rows"] if r["source"]=="pve_qemu")
    assert ship["external"]=="112" and not ship["linked"] and far["plan"][ship["ref"]][0]=="create"
    # An approved preview belongs to its own connection.
    batch=dict(provider="proxmox",connection="club",proof=far["batch"],reason="Watch the harbor")
    post(apply,batch,409)
    save("link",409,ref=ship["ref"],action="create",provider="proxmox",connection="club",proof=ship["proof"],reason="Watch")
    assert post(apply,dict(batch,connection="harbor"))["applied"]==1
    assert len(state()["item"])==4
    harbor_down.append(True)
    post(scan+"&connection=harbor",{},502)
    post(scan+"&connection=club",{})
    message=post(url+"test",dict(revision=store()["revision"]))["message"]
    assert "club: 4 resources" in message and "harbor: cannot be read" in message
    harbor_down.clear()
    def switch(action,status=200):
        post(url+"connection",dict(action=action,cluster="harbor",revision=store()["revision"]),status)
    switch("explode",422)
    switch("pause")
    assert clusters()==["club"] and store()["enabled"]
    post(scan+"&connection=harbor",{},422)
    post(scan+"&connection=club",{})
    switch("resume")
    assert clusters()==["club","harbor"]
    # Another cluster must not take over an alias that already has reviewed records.
    ships=list(harbor)
    harbor[1]=dict(harbor[1],name="Windmill")
    moved=dict(second,endpoint="https://harbor.invalid:443",replace=True)
    link(moved,409)
    assert proxmox.config("harbor")["endpoint"]==second["endpoint"]
    link(dict(second,replace=True))
    link(dict(moved,same_cluster=True))
    harbor[:]=ships
    # Replace one token, then remove one connection. The other one is untouched.
    link(dict(second,endpoint="https://harbor.invalid",replace=True))
    assert proxmox.config("harbor")["endpoint"]=="https://harbor.invalid"
    post(url+"connection",dict(action="disconnect",cluster="harbor",revision=store()["revision"]-1),409)
    post(url+"connection",dict(action="disconnect",cluster="moon",revision=store()["revision"]),404)
    post(url+"connection",dict(action="disconnect",cluster="harbor",revision=store()["revision"]))
    assert list(proxmox.connections())==["club"] and store()["enabled"]
    assert len(state()["item"])==4 and post(scan,{})["rows"][1]["unchanged"]
    # A file saved before several connections were possible.
    from core import vault; vault.write(proxmox.key_path(),json.dumps(dict(cfg,ca="")))
    assert store()["connections"]==[dict(cluster="club",endpoint=cfg["endpoint"],paused=False)] and post(scan,{})["rows"][1]["unchanged"]
    link(second)
    assert list(proxmox.connections())==["club","harbor"]
    for name in ("harbor","club"):
        post(url+"connection",dict(action="disconnect",cluster=name,revision=store()["revision"]))
    assert not proxmox.ready() and not store()["enabled"] and store()["installed"]
    link(cfg)
    post(url+"remove",dict(revision=store()["revision"]))
    assert not proxmox.ready()
    post(scan,{},422)
    assert len(state()["source"])==4
    save("item",name="Second scope",category="Host",reason="Watch moon",fields=dict(address="192.0.2.4"))
    # Two CIs with one address are no question for the list of people. Where CIs look alike, one page asks, and only for a clear sign.
    assert client.get("/graph/manage").json()["candidates"]==[] and client.get("/inventory/doubles").json()["pairs"]==[]
    assert len(state()["item"])==5
    post(url+"install",dict(revision=store()["revision"]))
    link(cfg)
    resources[1].update(status="stopped")
    resources[2].update(status="stopped",maxcpu=5)
    before=state()["revision"]
    result=post(scan,{})
    assert result["plan"][vm["ref"]][0]=="unchanged" and result["plan"][result["rows"][2]["ref"]][0]=="refresh"
    assert state()["revision"]==before
    history="/inventory/history/source/"+vm["ref"]
    saved=len(client.get(history).json())
    assert post(apply,dict(provider="proxmox",proof=result["batch"],reason="Count telescope slots"))["applied"]==1
    assert len(client.get(history).json())==saved+1
    assert state()["item"][guest]["resolved"]["power_state"]["value"]=="stopped"
    row=post(scan,{})["rows"][1]
    assert row["unchanged"] and row["state"]==row["saved"]
    # A linked record that is no longer returned is reported, and only complete runs count.
    twin=dict(type="qemu",node="sky",name="Sundial",vmid=140,maxcpu=1,status="running")
    resources.append(twin)
    row=next(r for r in post(scan,{})["rows"] if r["name"]=="Sundial")
    save("link",ref=row["ref"],action="create",provider="proxmox",proof=row["proof"],reason="Shows the time")
    sundial=state()["link"][row["ref"]]["target"]
    result=post(scan,{})
    assert result["outcome"]=="complete" and not result["missing"]
    resources.remove(twin)
    revision=state()["revision"]
    gone=post(scan,{})
    assert [(m["name"],m["missed"],m["item"]) for m in gone["missing"]]==[("Sundial",1,sundial)]
    first_seen=gone["missing"][0]["last_seen"]
    with patch("apps.proxmox.resources",side_effect=httpx.ConnectError("down "+secret)):
        post(scan,{},502)
    kept=list(resources)
    resources[:]=[r for r in resources if r["type"]!="lxc"]
    partial=post(scan,{})
    assert partial["outcome"]=="partial" and "pve_lxc" in partial["problem"]
    assert [m["missed"] for m in partial["missing"]]==[1]
    resources[:]=kept
    again=post(scan,{})["missing"]
    assert [m["missed"] for m in again]==[2] and again[0]["last_seen"]==first_seen
    assert state()["revision"]==revision and state()["item"][sundial].get("life") is None
    past="/inventory/runs?provider=proxmox&connection=club"
    log=client.get(past)
    assert [r["outcome"] for r in log.json()["runs"][:5]]==["complete","partial","failed","complete","complete"]
    assert secret not in log.text and not client.get("/inventory/runs?provider=proxmox&connection=harbor2").json()["runs"]
    client.auth=("reader",login)
    assert client.get(past).status_code==403
    client.auth=("guide",login)
    resources.append(twin)
    assert not post(scan,{})["missing"]
    resources.remove(twin)
    assert [m["missed"] for m in post(scan,{})["missing"]]==[1]
    save("item",action="life",ref=sundial,life="retired",anyway=True,reason="Given away")
    assert not post(scan,{})["missing"]
    # The network addresses, which tell other tools which machine this is. One confirmation, no review each.
    resources[0].update(status="online")
    wires.update({"nodes/sky/network":[dict(iface="vmbr0",address="192.0.2.40",gateway="192.0.2.1"),dict(iface="vmbr1",address="198.51.100.1"),dict(iface="eno1")],"nodes/sky/version":dict(version="9.1.2",release="9.1",repoid="excluded"),
                  f"nodes/{resources[1]['node']}/qemu/112/config":dict(net10="virtio=02:00:00:00:0B:02,bridge=vmbr1",net0="virtio=02:00:00:00:0B:01,bridge=vmbr0,tag=20",description="excluded",sshkeys="excluded"),
                  "nodes/sky/lxc/113/config":dict(net0="name=eth0,bridge=vmbr0,hwaddr=02:00:00:00:0B:03,ip=192.0.2.44/24")})
    result=post(scan,{})
    told=[{k:v for k,v in r["fields"].items() if k in ("mac","address")} for r in result["rows"][:3]]
    assert told==[dict(address="192.0.2.40"),dict(mac="02:00:00:00:0b:01, 02:00:00:00:0b:02"),dict(mac="02:00:00:00:0b:03",address="192.0.2.44")],told
    assert (result["rows"][0]["fields"]["software"],result["rows"][0]["fields"]["version"])==("Proxmox VE","9.1.2")
    assert "excluded" not in str(result) and "unread" not in str(result)
    assert [result["plan"][r["ref"]][0] for r in result["rows"][:2]]==["refresh","refresh"],result["plan"]
    assert post(apply,dict(provider="proxmox",proof=result["batch"],reason="Know them by address"))["applied"]>=2
    assert ("MAC","02000000"+"0b02") in reconcile.signals("",state()["source"][vm["ref"]]["fields"])
    good=dict(wires)
    # Refused, or the node does not answer: what is known stays, and nobody has to look.
    for silent in (403,595):
        wires.update({k:silent for k in wires})
        assert all(r["unchanged"] for r in post(scan,{})["rows"][:2])
    # Only the version does not answer: the version that is known stays as well.
    wires.update(good); wires["nodes/sky/version"]=595
    assert all(r["unchanged"] for r in post(scan,{})["rows"][:2])
    wires.update(good)
    # Another address is another card or another machine. A person looks.
    wires[f"nodes/{resources[1]['node']}/qemu/112/config"]=dict(net0="virtio=02:00:00:00:0C:01,bridge=vmbr0")
    wires["nodes/sky/network"]=[]
    assert post(scan,{})["plan"][vm["ref"]][0]=="review"
    wires.update(good)
    assert all(r["unchanged"] for r in post(scan,{})["rows"][:2])
    # The hardware ID is learned without a question. A machine number that was given to a new machine never changes the old CI by itself.
    place=f"nodes/{resources[1]['node']}/qemu/112/config"; mine="0b5c7d1e-1111-4222-8333-0123456789ab"
    wires[place]=dict(good[place],smbios1=f"uuid={mine.upper()},base64=1"); result=post(scan,{})
    assert result["rows"][1]["raw"]["uuid"]==mine and result["plan"][vm["ref"]][0]=="refresh",result["plan"][vm["ref"]]
    post(apply,dict(provider="proxmox",proof=result["batch"],reason="Know it by its hardware")); assert post(scan,{})["rows"][1]["unchanged"]
    # Another network card in the same machine is still a look, but the same machine.
    wires[place]=dict(wires[place],net0="virtio=02:00:00:00:0C:01,bridge=vmbr0"); assert "new machine" not in post(scan,{})["plan"][vm["ref"]][1]
    known,called=state(),resources[1]["name"]; old=known["link"][vm["ref"]]["target"]
    resources[1]["name"]="Other lamp"; wires[place]=dict(net0="virtio=02:00:00:00:0C:09,bridge=vmbr0",smbios1="uuid=0b5c7d1e-1111-4222-8333-000000000000")
    result=post(scan,{}); assert result["plan"][vm["ref"]]==["review","It has another hardware ID than before. Is it a new machine"] and not [p for p in result["placements"] if p["guest"]==old],result["plan"][vm["ref"]]
    find=lambda:next((t["key"],c) for t in client.get("/tasks").json()["tasks"] for c in t.get("cards",()) if c["what"]=="other")
    def say(**more):
        key,c=find(); return post("/tasks/answer",dict(task=key,replies=[dict(card=c["id"],version=c["version"],answer="accept",**more)]))
    assert find()[1]["question"]==f"“Other lamp” stands where “{known['item'][old]['name']}” was. Is it a new machine?",find()
    a=say(); now=state(); assert len(now["item"])==len(known["item"])+1 and now["item"][old]["resolved"]!=now["item"][now["link"][vm["ref"]]["target"]]["resolved"] and now["link"][vm["ref"]]["target"]!=old
    assert now["item"][old]["name"]==known["item"][old]["name"]; post("/tasks/undo",dict(answers=a["answers"])); assert state()["link"][vm["ref"]]["target"]==old
    # The same machine after all, such as one that was restored with a new number.
    a=say(target=old); assert "It is still" in a["said"] and state()["link"][vm["ref"]]["target"]==old and len([i for i in state()["item"].values() if not i.get("withdrawn")])==len([i for i in known["item"].values() if not i.get("withdrawn")])
    post("/tasks/undo",dict(answers=a["answers"])); resources[1]["name"]=called; wires[place]=dict(good[place],smbios1=f"uuid={mine}"); assert post(scan,{})["rows"][1]["unchanged"]
    # More memory is a new detail of the same machine. Before somebody retires it, Proxmox is one of those who still have it.
    # A kernel that keeps a little more for itself is no change, so nobody is asked about it.
    memory=resources[1]["maxmem"]; resources[1]["maxmem"]=memory+1; r=post(scan,{}); assert memory==1024 and r["plan"][vm["ref"]][0]=="unchanged"; resources[1]["maxmem"]=memory+2; assert post(scan,{})["plan"][vm["ref"]][0]=="refresh"
    resources[1]["maxmem"]=4096; assert post(scan,{})["plan"][vm["ref"]][0]=="refresh"; resources[1]["maxmem"]=memory
    assert f"The machine still exists in Proxmox as “{called}”." in [p["text"] for p in client.get("/inventory/leaving/"+old).json()["points"]]
    # Its records are machines. A service with the same name is not offered for one, and nobody can make a service of one.
    foghorn=save("item",name="Foghorn",category="Business service",reason="Warns ships",fields={})
    two=[dict(type="qemu",node="sky",name=n,vmid=v,maxcpu=1,status="running") for n,v in (("Foghorn",151),("Buoy",152))]; resources+=two; result=post(scan,{})
    horn=next(r for r in result["rows"] if r["name"]=="Foghorn"); assert horn["matches"]==[foghorn] and horn["ref"] not in result["offers"]
    key,c=next((t["key"],c) for t in client.get("/tasks").json()["tasks"] for c in t.get("cards",()) if "Buoy" in c["question"])
    buoy=lambda category,code:post("/tasks/answer",dict(task=key,replies=[dict(card=c["id"],version=c["version"],answer="accept",category=category)]),code)
    buoy("Business service",422); a=buoy("Host",200); post("/tasks/undo",dict(answers=a["answers"]))
    for r in two: resources.remove(r)
    # A person can say that a record is not needed. Nothing is created, and it stays away until it changes.
    pattern=dict(type="qemu",node="sky",name="Lamp pattern",vmid=9000,maxcpu=2,status="stopped",template=1)
    resources.append(pattern)
    result=post(scan,{})
    row=next(r for r in result["rows"] if r["name"]=="Lamp pattern")
    assert result["plan"][row["ref"]][0]=="review" and "template" in result["plan"][row["ref"]][1]
    waiting=lambda: [f["name"] for s in client.get("/inventory/findings").json()["sources"]
                     if s["provider"]=="proxmox" for f in s["findings"]]
    assert "Lamp pattern" in waiting()
    items=state()["item"]
    decide=lambda code=200,**k: post("/inventory",dict(revision=state()["revision"],kind="link",provider="proxmox",
                                                      ref=row["ref"],**k),code)
    decide(422,action="skip",proof=row["proof"],reason=" ")
    decide(409,action="skip",proof="old",reason="Only a pattern")
    client.auth=("reader",login)
    post("/inventory",dict(revision=0,kind="link",provider="proxmox",ref=row["ref"],action="skip",
                           proof=row["proof"],reason="Only a pattern"),403)
    client.auth=("guide",login)
    for action,target in (("create",""),("distinct",""),("link",next(iter(items)))):
        decide(422,action=action,target=target,proof=row["proof"],reason="Make it a machine")
    decide(action="skip",proof=row["proof"],reason="Only a pattern")
    assert state()["item"]==items and row["ref"] not in state()["source"] and "Lamp pattern" not in waiting()
    pattern["status"]="running"
    for _ in range(2):
        result=post(scan,{})
        assert result["plan"][row["ref"]][0]=="skipped" and "Lamp pattern" not in waiting()
    assert not any(m["name"]=="Lamp pattern" for m in result["missing"])
    assert client.get("/graph/manage").status_code==200
    pattern["maxcpu"]=4
    result=post(scan,{})
    assert result["plan"][row["ref"]][0]=="review" and "changed since" in result["plan"][row["ref"]][1]
    assert "Lamp pattern" in waiting()
    pattern["maxcpu"]=2
    assert post(scan,{})["plan"][row["ref"]][0]=="skipped"
    decide(action="undo",reason="Look again")
    assert post(scan,{})["plan"][row["ref"]][0]=="review" and "Lamp pattern" in waiting()
    # A new machine that is not needed is left out of the batch. A linked one cannot be declined.
    pattern.update(template=0,name="Old lamp",vmid=9001)
    result=post(scan,{})
    row=next(r for r in result["rows"] if r["name"]=="Old lamp")
    assert result["plan"][row["ref"]][0]=="create"
    decide(action="skip",proof=row["proof"],reason="No longer used")
    assert post(scan,{})["plan"][row["ref"]][0]=="skipped"
    decide(action="create",proof=row["proof"],reason="Needed after all")
    pattern["maxcpu"]=6
    row=next(r for r in post(scan,{})["rows"] if r["name"]=="Old lamp")
    assert row["linked"]
    decide(422,action="skip",proof=row["proof"],reason="No longer used")
    pattern.update(maxcpu=2,template=1)
    result=post(scan,{})
    assert "turned into a template" in result["plan"][row["ref"]][1]
    resources.remove(pattern)
print("PASS Proxmox inventory, authority and reconciliation")
from core.inventory import primary
assert primary(state(),"Host","vmid")=="Proxmox"
assert primary(state(),"Host","owner")=="Manual"
assert primary(state(),"Virtual machine","cpu_count")=="Manual"
assert primary(state(),"Container","cpu_count")=="Proxmox"
assert primary(state(),"Storage system","capacity_bytes")=="Proxmox"
print("PASS Proxmox default and inherited field roles")
