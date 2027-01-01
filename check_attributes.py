"""Apps use the agreed names. An invented one is refused, and a value of the wrong type is not taken over."""
import json
import os
from uuid import uuid4

tenant, token = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic", APP_STORE_ADMIN="basic:nobody", APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps(dict(guide=dict(tenant=tenant,token=token,role="administrator"))))
from fastapi.testclient import TestClient
from api import app
from apps import official_registry
from core.providers import APPS
from core.attributes import LIST, accept, problems

for package in APPS.values():
    assert not problems(package.manifest)
assert official_registry()
invented = dict(discovery=dict(lamps={"class":"host","attributes":["hostname","ram_mb","x-glow"],"state":["hostname"]},
                               moons={"class":"x-moon","attributes":[]}))
found = problems(invented)
assert len(found) == 4 and "Use memory_bytes" in found[0] and "x-glow" in found[1] and "x-moon" in found[3], found
assert accept(["memory_bytes","shared","hostname","ram_mb"],
              dict(memory_bytes="8 GB",shared=1,hostname="",ram_mb=8,cpu_count=4)) == {}
assert accept(["cpu_count","shared"],dict(cpu_count=4,shared=True)) == dict(cpu_count=4,shared=True)
assert accept(["cpu_count"],dict(cpu_count=True)) == {}

client = TestClient(app)
assert client.get("/attributes").status_code == 401 and client.get("/units.js").status_code == 401
client.auth = ("guide",token)
assert client.get("/attributes").json()["attributes"] == LIST and client.get("/units.js").status_code == 200


def save(code=200, **k):
    revision = client.get("/inventory").json()["revision"]
    response = client.post("/inventory",headers={"X-Rooksaga":"1"},json=dict(revision=revision,kind="item",
        name="Dome computer",category="Host",reason="Moves the dome",**k))
    assert response.status_code == code, response.text
    return response.json()


item = save(fields=dict(memory_bytes=8589934592,colour="Blue"))["ref"]
assert "Memory" in save(422,ref=item,fields=dict(memory_bytes="8 GB"))["detail"]
save(422,fields=dict(shared="yes"))
save(ref=item,fields=dict(memory_bytes=17179869184))
assert client.get("/inventory").json()["item"][item]["fields"] == dict(memory_bytes=17179869184)

# A replaced name: old records are read under the new one, a new app is refused, and two different values both stay.
from core.attributes import renamed
LIST["ram_bytes"] = dict(LIST["memory_bytes"],label="Old memory",aliases=[],replaced_by="memory_bytes")
try:
    assert renamed(dict(ram_bytes=5,colour="Blue")) == dict(memory_bytes=5,colour="Blue")
    assert renamed(dict(ram_bytes=5,memory_bytes=5)) == dict(memory_bytes=5) and renamed(dict(ram_bytes=5,memory_bytes=6)) == dict(ram_bytes=5,memory_bytes=6)
    refused = problems(dict(discovery=dict(lamps={"class":"host","attributes":["ram_bytes"]})))
    assert len(refused) == 1 and "Use memory_bytes" in refused[0], refused
    del LIST["ram_bytes"]["replaced_by"]
    before = save(fields=dict(ram_bytes=4096))["ref"]
    LIST["ram_bytes"]["replaced_by"] = "memory_bytes"
    read = lambda key:client.get("/inventory").json()["item"][key]["fields"]
    assert read(before) == dict(memory_bytes=4096)
    assert read(save(fields=dict(ram_bytes=8192))["ref"]) == dict(memory_bytes=8192)
finally:
    del LIST["ram_bytes"]
print("PASS apps and people use the agreed attributes and units")
