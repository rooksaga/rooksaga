"""Fixed read endpoints. Private connector configuration is separate from events."""
import json
from pathlib import Path
import re
import ssl
import time

from apps.saved import Closed,Saved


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


DAYS=("mon","tue","wed","thu","fri","sat","sun")
DAY_NAMES=("Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday")
SHORT={"hourly":"*:00","daily":"00:00","weekly":"mon 00:00","monthly":"*-*-1 00:00"}


def spread(text,top):
    """The numbers that one part of a calendar event means: 5 or 1,2 or 8..17 or */2 or 1/6."""
    found=set()
    for part in text.split(","):
        part,_,step=part.partition("/")
        first,_,last=part.partition("..")
        low=0 if first=="*" else int(first)
        high=int(last) if last else top-1 if first=="*" or step else low
        if not 0<=low<=high<top:
            raise ValueError()
        found|=set(range(low,high+1,int(step) if step else 1))
    return found


def rhythm(event):
    """When a job runs, for a person, and the longest pause between two runs in hours. A pause that cannot be told is None."""
    event=" ".join(event.split())
    days,times,monthly=set(range(7)),None,False
    try:
        for part in SHORT.get(event.lower(),event.lower()).split():
            if re.fullmatch(r"[a-z.,]+",part):
                days=set()
                for one in part.split(","):
                    first,_,last=one.partition("..")
                    a,b=DAYS.index(first[:3]),DAYS.index((last or first)[:3])
                    days|={d%7 for d in range(a,(b if b>=a else b+7)+1)}
            elif "-" in part:
                if part not in ("*-*-*","*-*"):
                    if not re.fullmatch(r"(?:\*-)?\*-\d{1,2}",part):
                        return event,None
                    monthly=int(part.rsplit("-",1)[1])
            else:
                hours,_,minutes=part.rpartition(":") if part.count(":")<2 else part.rsplit(":",1)[0].partition(":")
                times=sorted(h*60+m for h in spread(hours or "*",24) for m in spread(minutes,60))
    except (ValueError,IndexError):
        return event,None
    times=[0] if times is None else times
    runs=sorted(d*1440+t for d in days for t in times)
    pauses=[b-a for a,b in zip(runs,[*runs[1:],runs[0]+7*1440])]
    if len(times)<=3:
        at="at "+" and ".join(f"{t//60:02}:{t%60:02}" for t in times)
    elif len(days)==7 and len(set(pauses))==1:
        n,word=(pauses[0]//60,"hour") if pauses[0]%60==0 else (pauses[0],"minute")
        at=f"every {n} {word}s" if n>1 else f"every {word}"
    else:
        at=f"{len(times)} times a day"
    if monthly and len(days)<7:
        return event,None
    if monthly:
        return f"On day {monthly} of every month {at}",31*24
    row=sorted(days)
    day="Every day" if len(row)==7 else f"{DAY_NAMES[row[0]]} to {DAY_NAMES[row[-1]]}" if len(row)>2 and row==list(range(row[0],row[-1]+1)) else ", ".join(DAY_NAMES[d] for d in row)
    return (at[0].upper()+at[1:] if len(row)==7 and not at.startswith("at") else day+" "+at),-(-max(pauses)//60)


def permit(settings):
    """What a person runs once on a node, so that the jobs can be read. It opens nothing else and changes no job."""
    token=settings["token_id"]
    return "\n".join(f"pveum acl modify / -{kind} '{who}' -role PVEAuditor -propagate 0" for kind,who in (("user",token.split("!")[0]),("token",token)))+"\n"


def jobs(settings):
    """The backup jobs of the cluster in the words of the core: when, where to, which machines and which not."""
    from discovery import digest
    guests=[]
    for obj in resources(settings):
        if obj["type"] in ("qemu","lxc"):
            number=str(int(obj["vmid"]))
            guests.append(dict(ref=digest(["Proxmox",settings["cluster"],"pve_"+obj["type"],number]),number=number,name=str(obj.get("name") or number)[:255],node=obj.get("node"),pool=obj.get("pool")))
    with opened(settings,10) as client:
        def ask(path):
            response=client.get(settings["endpoint"]+"/api2/json"+path)
            if response.status_code==403:
                raise Closed("The token may not read the backup jobs yet.")
            response.raise_for_status()
            return response.json()["data"]
        told=ask("/cluster/backup")
        # Without the right for storage the answer is empty, and the name of the place has to do.
        stores={s["storage"]:s for s in ask("/storage")}
    found=[]
    for j in told:
        if j.get("type","vzdump")!="vzdump":
            continue
        on,out,note=[g for g in guests if not j.get("node") or g["node"]==j["node"]],set(re.split(r"[,;\s]+",str(j.get("exclude") or ""))),""
        listed=[n for n in re.split(r"[,;\s]+",str(j.get("vmid") or "")) if n]
        everything=bool(int(j.get("all") or 0)) or bool(j.get("pool"))
        if j.get("pool"):
            on=[g for g in on if g["pool"]==j["pool"]]
            note="" if on else "It takes a pool, but the token may not see which machines are in it. Give it the role PVEAuditor for the path /pool."
        elif not everything:
            known={g["number"]:g for g in on}
            on=[known.get(n) or dict(ref=digest(["Proxmox",settings["cluster"],"pve_qemu",n]),number=n,name=n) for n in listed]
        rows=lambda some:[dict(ref=g["ref"],number=g["number"],name=g["name"]) for g in some]
        when=j.get("schedule") or " ".join(str(j[k]) for k in ("dow","starttime") if j.get(k))
        said,hours=rhythm(str(when)[:200])
        store=stores.get(j.get("storage"),{})
        found.append(dict(id=str(j["id"])[:200],title=" ".join(str(j.get("comment") or "").split())[:120],on=str(j.get("enabled",1)) not in ("0","False"),when=said,hours=hours,everything=everything,note=note,
                          has=rows(g for g in on if g["number"] not in out),without=rows(g for g in on if g["number"] in out) if everything else [],
                          place=dict(name=str(j.get("storage") or "")[:120],host=str(store.get("server") or "")[:255])))
    return found


RUNS=4  # So many of the last backup runs are looked at.
REACH=re.compile(r"(?i)can't connect to|no route to host|connection (?:refused|timed out)|could not activate storage|is not online")


def plain(text,names):
    """The reason of a failure in words for a person. What is not known here stays empty, and the words of the tool are kept beside it."""
    if held:=re.search(r"device '[^']*' already in use by VMID '(\d+)'",text):
        return f"It cannot start for the backup, because {names.get(held[1],'machine '+held[1])} uses its hardware."
    if REACH.search(text):
        return "The place for the backups could not be reached."
    if re.search(r"(?i)no space left|not enough (?:free )?space|quota exceeded",text):
        return "The place for the backups is full."
    if re.search(r"(?i)is locked|can't lock file|got timeout",text):
        return "It was locked by something else, for example by an earlier backup."
    return ""


def runs(settings,before):
    """The last backup runs: when, what was copied, and what failed for which reason. A run that was read once is not read again."""
    from datetime import datetime,timezone
    from discovery import digest
    data=resources(settings)
    guests={str(int(o["vmid"])):(digest(["Proxmox",settings["cluster"],"pve_"+o["type"],str(int(o["vmid"]))]),str(o.get("name") or o["vmid"])[:255]) for o in data if o["type"] in ("qemu","lxc")}
    names={n:g[1] for n,g in guests.items()}
    moment=lambda t:datetime.fromtimestamp(int(t),timezone.utc).isoformat()
    known,found={r["id"]:r for r in before},[]
    with opened(settings,15) as client:
        for node in sorted(o["node"] for o in data if o["type"]=="node" and o.get("status")=="online" and re.fullmatch(r"[A-Za-z0-9-]{1,63}",o["node"])):
            base=f"{settings['endpoint']}/api2/json/nodes/{node}/tasks"
            response=client.get(base,params=dict(typefilter="vzdump",limit=RUNS*3))
            if response.status_code==403:
                continue
            response.raise_for_status()
            # A run without an end is still going on. It is read next time.
            for task in [t for t in response.json()["data"] if t.get("endtime")][:RUNS]:
                upid=task["upid"]
                if not re.fullmatch(r"UPID:[A-Za-z0-9:@!._-]{1,200}",upid):
                    continue
                if upid in known:
                    found.append(known[upid])
                    continue
                told=client.get(f"{base}/{upid}/log",params=dict(limit=20000))
                lines=[str(l.get("t",""))[:400] for l in told.json()["data"]] if told.status_code==200 else []
                text="\n".join(lines)
                failed={n:why for n,why in re.findall(r"ERROR: Backup of VM (\d+) failed - (.*)",text) if n in guests}
                done=[n for n in re.findall(r"Finished Backup of VM (\d+)",text) if n in guests and n not in failed]
                status=" ".join(str(task.get("status") or "").split())[:300]
                worked=status=="OK" or status.startswith("WARNINGS")
                found.append(dict(id=upid,node=node,at=moment(task["starttime"]),worked=worked,why="" if worked or failed else plain(status,names),raw="" if worked or failed else status,
                                  done=[guests[n][0] for n in done],failed=[dict(ref=guests[n][0],name=names[n],why=plain(w,names),raw=" ".join(w.split())[:300]) for n,w in failed.items()]))
    return sorted(found,key=lambda r:r["at"],reverse=True)
