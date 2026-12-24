"""Fixed read endpoints. Private connector configuration is separate from events."""
import json
from pathlib import Path
import re
import ssl
import time

from apps.saved import Saved


manifest=json.loads(Path(__file__).with_name("manifest.json").read_text())
RULES=manifest["discovery"]
# An address can be set in several places, so a person keeps the last word on it.
PRIMARY={k:"Proxmox" for rule in RULES.values() for k in rule["attributes"] if k!="address"}


BUDGET=25  # Seconds for all network settings together.
LABEL,THING="Proxmox","cluster"
WRONG="Check HTTPS address, alias, token ID, secret and CA certificate."
saved=Saved("proxmox","PROXMOX_PRIVATE_DIR")
key_path,ready,connections,config=saved.key_path,saved.ready,saved.connections,saved.config
conflict,save_key,pause,forget=saved.conflict,saved.save_key,saved.pause,saved.forget


def validate(values):
    address=values["endpoint"].strip().rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::(?:8006|443))?",address):
        raise ValueError()
    cluster=values["cluster"].strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}",cluster):
        raise ValueError()
    token_id=values["token_id"].strip()
    secret=values["secret"].strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+![A-Za-z0-9_.-]+",token_id):
        raise ValueError()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{16,256}",secret):
        raise ValueError()
    ca=values.get("ca","").strip()
    if ca and not re.fullmatch(r"-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----",ca):
        raise ValueError()
    return dict(endpoint=address,cluster=cluster,token_id=token_id,secret=secret,ca=ca)


def opened(settings,seconds):
    import httpx
    tls=ssl.create_default_context(cadata=settings["ca"] or None)
    token="PVEAPIToken="+settings["token_id"]+"="+settings["secret"]
    return httpx.Client(verify=tls,timeout=seconds,trust_env=False,follow_redirects=False,headers={"Authorization":token})


def resources(settings):
    with opened(settings,10) as client:
        with client.stream("GET",settings["endpoint"]+"/api2/json/cluster/resources") as response:
            response.raise_for_status()
            raw=bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw)>8_000_000:
                    raise ValueError()
    data=json.loads(raw)["data"]
    if not isinstance(data,list) or not data or len(data)>20000:
        raise ValueError()
    return data


def taken(told,host):
    """The slots and ports of the host that this machine takes for itself. A shared slice of a card is not the whole card."""
    found=set()
    for key,value in told.items():
        if not re.fullmatch(r"(?:hostpci|usb)[0-9]{1,2}",key) or not isinstance(value,str):
            continue
        parts=dict(p.split("=",1) if "=" in p else ("host",p) for p in value.split(","))
        kind="PCI" if key.startswith("hostpci") else "USB"
        if "mdev" in parts:
            continue
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}",parts.get("mapping","")):
            found.add(f"{host} · {kind} mapping {parts['mapping']}")
        # Several slots can stand in one line. The function behind the dot is a part of the same card.
        for one in parts.get("host","").lower().split(";"):
            if kind=="PCI" and (m:=re.fullmatch(r"(?:([0-9a-f]{4}):)?([0-9a-f]{2}:[0-9a-f]{2})(?:\.[0-7])?",one)):
                found.add(f"{host} · PCI "+(m[1]+":" if m[1] not in (None,"0000") else "")+m[2])
            elif kind=="USB" and re.fullmatch(r"[0-9]{1,3}-[0-9]{1,3}(?:\.[0-9]{1,3})*",one):
                found.add(f"{host} · USB port {one}")
            elif kind=="USB" and re.fullmatch(r"(?:0x)?[0-9a-f]{4}:(?:0x)?[0-9a-f]{4}",one):
                found.add(f"{host} · USB device {one.replace('0x','')}")
    return ", ".join(sorted(found))


def networks(settings,data):
    """The network addresses of nodes and machines, which say what another tool talks about, and the parts of the host a machine takes.

    Nothing else of the settings is kept. A node that does not answer is asked once, and what is known stays."""
    from concurrent.futures import ThreadPoolExecutor
    from ipaddress import ip_interface
    import httpx
    silent,until=set(),time.monotonic()+BUDGET

    def addresses(texts):
        return [str(ip_interface(t).ip) for t in texts if re.fullmatch(r"[0-9a-fA-F.:]+(/[0-9]+)?",t)]

    def running(node):
        """Which version runs there. Refused is about the token, and the address still counts.

        Another failure is about the node. Then nothing is reported, so that what is known stays."""
        response=client.get(settings["endpoint"]+f"/api2/json/nodes/{node}/version")
        if response.status_code in (401,403):
            return {}
        response.raise_for_status()
        version=response.json()["data"]["version"]
        return dict(software="Proxmox VE",version=version) if re.fullmatch(r"[0-9][0-9a-zA-Z.~+-]{0,40}",version) else {}

    def ask(obj):
        node,kind=obj["node"],obj["type"]
        if node in silent or time.monotonic()>until:
            return None
        path=f"/api2/json/nodes/{node}/"+("network" if kind=="node" else f"{kind}/{int(obj['vmid'])}/config")
        try:
            response=client.get(settings["endpoint"]+path)
            response.raise_for_status()
            told=response.json()["data"]
            if kind=="node":
                own=[i for i in told if i.get("address")]
                own=[i for i in own if i.get("gateway")] or own
                return (dict(address=addresses([own[0]["address"]])[0]) if len(own)==1 else {})|running(node)
            nets=[told[k] for k in sorted((k for k in told if re.fullmatch(r"net[0-9]+",k)),key=lambda k:int(k[3:]))]
            macs=[found[0].lower() for n in nets if (found:=re.search(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}",n))]
            fixed=addresses([v for n in nets for v in re.findall(r"(?:^|,)ip=([^,]+)",n)]) if kind=="lxc" else []
            system=re.search(r"(?:^|,)uuid=([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})(?:,|$)",str(told.get("smbios1") or ""))
            return dict(mac=", ".join(macs),uuid=system[1].lower() if system else None,address=fixed[0] if fixed else None,uses_device=taken(told,settings["cluster"]+"/"+node) if kind=="qemu" else None)
        except httpx.HTTPStatusError as exc:
            # Refused is about the rights of the token. Another error is about the node, so it is left alone.
            if exc.response.status_code not in (401,403):
                silent.add(node)
        except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError):
            silent.add(node)
        return None

    # A template hands out new addresses to its copies.
    wanted=[o for o in data if o["type"]=="node" and o.get("status")=="online" or
            o["type"] in ("qemu","lxc") and not int(o.get("template") or 0)]
    wanted=[o for o in wanted if re.fullmatch("[a-zA-Z0-9._-]+",str(o["node"]))]
    down={o["node"] for o in data if o["type"]=="node" and o.get("status")!="online"}
    silent|=down
    with opened(settings,5) as client,ThreadPoolExecutor(max_workers=6) as pool:
        said=list(pool.map(ask,wanted))
    return {(o["type"],o["node"] if o["type"]=="node" else int(o["vmid"])):s for o,s in zip(wanted,said) if s is not None}


def normalize(data,cluster,wires=None):
    from attributes import accept
    from discovery import digest
    rows={}
    status={source:0 for source in RULES}
    storage={}
    def emit(source,key,name,values):
        if not isinstance(name,str) or not name.strip() or len(name)>255 or "\0" in name:
            raise ValueError()
        ref=digest(["Proxmox",cluster,source,str(key)])
        if ref in rows:
            raise ValueError()
        values["pve_cluster"]=cluster
        told=(wires or {}).get((source.removeprefix("pve_").replace("nodes","node"),key))
        values.update({k:v for k,v in (told or {}).items() if v})
        fields=accept(RULES[source]["attributes"],values)
        rows[ref]=dict(ref=ref,provider="Proxmox",instance=cluster,source=source,
                       external=str(key),name=name,fields=fields)
        if told is None and source!="pve_storage":
            rows[ref]["unread"]=True
        status[source]+=1
    for obj in data:
        kind=obj["type"]
        if kind not in ("node","qemu","lxc","storage"):
            continue
        node=obj["node"]
        if not isinstance(node,str) or not re.fullmatch("[a-zA-Z0-9._-]+",node):
            raise ValueError()
        values=dict(cpu_count=obj.get("maxcpu"),memory_bytes=obj.get("maxmem"),power_state=obj.get("status"))
        if kind=="node":
            emit("pve_nodes",node,node,dict(values,node_name=node))
        elif kind in ("qemu","lxc"):
            vmid=int(obj["vmid"])
            name=obj.get("name") or f"{kind}-{vmid}"
            emit("pve_"+kind,vmid,name,dict(values,vmid=vmid,guest_type=kind,guest_name=name,
                 virtualization_node=node,disk_bytes=obj.get("maxdisk"),template=bool(int(obj.get("template") or 0))))
        else:
            store=obj["storage"]
            if not isinstance(store,str) or not re.fullmatch("[a-zA-Z0-9._-]+",store):
                raise ValueError()
            shared=bool(int(obj.get("shared") or 0))
            key=store if shared else node+"/"+store
            entry=storage.setdefault(key,dict(nodes=set(),capacities=set(),storage_id=store,
                                               storage_type=obj.get("plugintype"),shared=shared))
            entry["nodes"].add(node)
            if obj.get("maxdisk"):
                entry["capacities"].add(int(obj["maxdisk"]))
    for key,entry in storage.items():
        caps=entry.pop("capacities")
        emit("pve_storage",key,key,dict(entry,storage_nodes=", ".join(sorted(entry["nodes"])),
            capacity_bytes=next(iter(caps)) if len(caps)==1 else None))
    if not rows:
        raise ValueError()
    return list(rows.values()),status


def discover(settings):
    data=resources(settings)
    return normalize(data,settings["cluster"],networks(settings,data))


POWER={"online":"working","running":"working","offline":"problem","stopped":"off"}


def live(settings,wanted):
    """Power, load and running time of nodes and guests, from the same single question as discovery."""
    from datetime import datetime,timedelta,timezone
    from live import answer,pick
    from reconcile import signals
    now,found=datetime.now(timezone.utc),{}
    for obj in resources(settings):
        if obj["type"]=="node":
            found["pve_nodes",obj["node"]]=obj
        elif obj["type"] in ("qemu","lxc"):
            found["pve_"+obj["type"],str(obj["vmid"])]=obj
    rows=[(signals(str(o.get("name") or o["node"]),{}),o) for o in found.values()]
    said={}
    for key,want in wanted.items():
        obj,by=pick(want,found,rows)
        if not obj:
            continue
        state=POWER.get(obj.get("status"),"unknown")
        up=obj.get("uptime") if state=="working" and type(obj.get("uptime")) is int and obj["uptime"]>0 else None
        readings=dict(uptime_seconds=up)
        if state=="working":
            if type(obj.get("cpu")) in (int,float):
                readings["cpu_percent"]=round(obj["cpu"]*100)
            if type(obj.get("mem")) is int and obj.get("maxmem"):
                readings["memory_percent"]=round(obj["mem"]*100/obj["maxmem"])
        said[key]=answer(state,(now-timedelta(seconds=up)).isoformat() if up else None,
                         "Running" if state=="working" else "",readings,[] if obj["type"]=="node" else ["On node "+str(obj["node"])],by=by)
    return said


def dots(settings):
    """The records, the parts of the host that machines take, and the processor of each node. It often tells which computer it is."""
    import httpx
    data=resources(settings)
    wires=networks(settings,data)
    rows,_=normalize(data,settings["cluster"],wires)
    for row in rows:
        if row["source"]=="pve_qemu" and (parts:=(wires.get(("qemu",int(row["external"]))) or {}).get("uses_device")):
            row["fields"]["uses_device"]=parts
    with opened(settings,6) as client:
        for row in rows:
            if row["source"]!="pve_nodes" or not re.fullmatch(r"[A-Za-z0-9-]{1,63}",row["name"]):
                continue
            try:
                response=client.get(settings["endpoint"]+f"/api2/json/nodes/{row['name']}/status")
                response.raise_for_status()
                name=response.json()["data"]["cpuinfo"]["model"]
                if isinstance(name,str) and 2<len(name)<=120:
                    row["fields"]["processor"]=" ".join(re.sub(r"\((?:R|TM|r|tm)\)|\bCPU\b","",name).split())
            except (httpx.HTTPError,ValueError,KeyError,TypeError):
                pass
    return rows


def test_connection(settings):
    return saved.test(discover)
