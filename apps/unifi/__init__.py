"""Network devices, networks and wired connections of a UniFi console. GET requests to a fixed list of paths."""
from contextlib import contextmanager
import hashlib
from ipaddress import ip_address, ip_network
import json
from pathlib import Path
import re
import ssl
from urllib.parse import urlsplit
from uuid import UUID

from apps.saved import Saved

manifest=json.loads(Path(__file__).with_name("manifest.json").read_text())
RULES=manifest["discovery"]
LEADS=tuple(RULES["unifi_devices"]["attributes"])
NETWORK=tuple(RULES["unifi_networks"]["attributes"])
LABEL,THING="UniFi","console"
LATER=("unifi_clients","unifi_wireless")
WRONG="Check the HTTPS address, the short name and the API key."

saved=Saved("unifi","UNIFI_PRIVATE_DIR")
key_path,ready,connections,config=saved.key_path,saved.ready,saved.connections,saved.config
conflict,save_key,pause,forget=saved.conflict,saved.save_key,saved.pause,saved.forget

BASE="/proxy/network/integration"
ID=r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
# Everything this app can ask for. The documented list of devices is only asked for those on a cable.
PATHS=re.compile(rf"/v1/sites(?:/{ID}/(?:devices/{ID}/statistics/latest|(?:devices|networks)(?:/{ID})?|clients))?")
WIRED,WIRELESS="type.eq('WIRED')","type.eq('WIRELESS')"
# The documented interface names the switch of a device, but not the port. An older one does, without a promise that it stays.
# Everything still works without it. Its answer covers every connected device. Of a wireless one only its
# address and its name are read, and the core drops everything that is written down nowhere before anything is saved.
OLDER="/proxy/network/api"
OLDER_PATHS=re.compile(r"/s/[a-z0-9]{1,32}/stat/(?:sta|device)")
PAGE,MOST=200,5000
KINDS={"gateway":"gateway","switching":"switch","accessPoint":"access point"}
NOT_OURS={"PENDING_ADOPTION","ADOPTING","DELETING"}


def validate(values):
    address=values["endpoint"].strip().rstrip("/")
    alias=values["cluster"].strip().lower()
    secret=values["secret"].strip()
    if (not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?",address) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}",alias)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{16,256}",secret)):
        raise ValueError()
    if (urlsplit(address).port or 443)>65535:
        raise ValueError()
    return dict(endpoint=address,cluster=alias,secret=secret,ca="")


def certificate(address):
    """What the console shows, without trusting it. No key is sent."""
    url=urlsplit(address)
    return ssl.get_server_certificate((url.hostname,url.port or 443),timeout=8)


def fingerprint(pem):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper()


def trust(pem):
    """Consoles issue their own certificate, and it does not name their address.
    After a person confirmed it, exactly this certificate is accepted and no other."""
    context=ssl.create_default_context(cadata=pem or None)
    if pem:
        context.check_hostname=False
        context.verify_flags=(context.verify_flags | ssl.VERIFY_X509_PARTIAL_CHAIN) & ~ssl.VERIFY_X509_STRICT
    return context


@contextmanager
def opened(settings):
    import httpx
    with httpx.Client(verify=trust(settings["ca"]),timeout=10,trust_env=False,follow_redirects=False) as client:
        def get(path,older=False,**query):
            if not (OLDER_PATHS if older else PATHS).fullmatch(path) or path.endswith("/clients") and query.get("filter") not in (WIRED,WIRELESS):
                raise ValueError()
            with client.stream("GET",settings["endpoint"]+(OLDER if older else BASE)+path,params=query,
                               headers={"X-API-KEY":settings["secret"],"Accept":"application/json"}) as response:
                response.raise_for_status()
                raw=bytearray()
                for chunk in response.iter_bytes():
                    raw.extend(chunk)
                    if len(raw)>8_000_000:
                        raise ValueError()
            return json.loads(raw)
        yield get


def pages(get,path,**query):
    """All entries, or an error. Half a list would look like missing devices."""
    rows=[]
    while True:
        page=get(path,offset=len(rows),limit=PAGE,**query)
        rows+=page["data"]
        if len(rows)>=page["totalCount"]:
            return rows
        if not page["data"] or len(rows)>MOST:
            raise ValueError()


def text(value,most=255):
    if not isinstance(value,str) or "\0" in value or len(value)>most:
        raise ValueError()
    return " ".join(value.split())


def tidy(name):
    return " ".join(str(name or "").replace("\0","").split())[:255]


def plain(value):
    """A MAC address in one way of writing."""
    mac=re.sub("[-:.]","",value).lower()
    if not re.fullmatch("[0-9a-f]{12}",mac):
        raise ValueError()
    return ":".join(mac[i:i+2] for i in range(0,12,2))


def plugged(get,site):
    """Switch and port by MAC address, and the wireless devices with their names. Nothing if this console does not say."""
    import httpx
    found,loose={},[]
    try:
        place=f"/s/{site['internalReference']}/stat/"
        for row in get(place+"sta",older=True)["data"]:
            if row.get("is_wired") and row.get("sw_mac") and type(row.get("sw_port")) is int:
                found[plain(row["mac"])]=(plain(row["sw_mac"]),row["sw_port"])
            if row.get("is_wired") is False:
                mac,given=plain(row["mac"]),tidy(row.get("name"))
                loose.append(dict(mac=mac,name=given or tidy(row.get("hostname")) or mac,given=bool(given)))
        for row in get(place+"device",older=True)["data"]:
            up=row.get("uplink") or {}
            if up.get("uplink_mac") and type(up.get("uplink_remote_port")) is int:
                found[plain(row["mac"])]=(plain(up["uplink_mac"]),up["uplink_remote_port"])
    except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError):
        return {},[]
    return found,loose


def made(get,site):
    """By MAC address: who made the network card, and the model if this console recognizes one of its own products."""
    import httpx
    try:
        rows=get(f"/s/{site['internalReference']}/stat/sta",older=True)["data"]
        return {plain(r["mac"]):dict(card_maker=text(r.get("oui") or ""),model=text(r.get("product_model") or "") if r.get("product_line") else "") for r in rows if r.get("is_wired")}
    except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError):
        return {}


def networks(get,place):
    """Networks with their VLAN and address range. A console from before they were offered has none to report."""
    import httpx
    try:
        rows=pages(get,place+"/networks")
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code==404:
            return []
        raise
    return [get(place+"/networks/"+str(UUID(row["id"]))) for row in rows]


def read(settings):
    """Records for review, how many of each kind, and what is plugged in by cable."""
    from attributes import accept
    from discovery import digest
    alias,rows,by_id,left_out,wired,ports=settings["cluster"],{},{},0,[],{}

    def add(source,external,name,uplink,fields):
        ref=digest([LABEL,alias,source,external])
        if ref in rows:
            raise ValueError()
        rows[ref]=dict(ref=ref,provider=LABEL,instance=alias,source=source,external=external,name=name,uplink=uplink,fields=fields)
        return ref

    with opened(settings) as get:
        for site in pages(get,"/v1/sites"):
            place,gateways,ranges="/v1/sites/"+str(UUID(site["id"])),[],[]
            for device in pages(get,place+"/devices"):
                if device["state"] in NOT_OURS:
                    left_out+=1
                    continue
                # The MAC address stays when a device is renamed, moved or added again.
                mac,key=plain(device["macAddress"]),str(UUID(device["id"]))
                by_id[key]=add("unifi_devices",mac,text(device["name"]) or text(device["model"]) or mac,
                    (get(place+"/devices/"+key).get("uplink") or {}).get("deviceId"),
                    accept(LEADS,dict(mac=mac,address=device.get("ipAddress"),maker="Ubiquiti",model=text(device["model"]),
                        kind=", ".join(KINDS[f] for f in KINDS if f in device["features"]),version=device.get("firmwareVersion"),
                        location=text(site["name"]),power_state=device["state"].lower().replace("_"," "))))
                if "gateway" in device["features"]:
                    gateways.append(key)
            for network in networks(get,place):
                if not network["enabled"]:
                    continue
                where=network.get("ipv4Configuration") or {}
                area=ip_network(f"{where['hostIpAddress']}/{where['prefixLength']}",strict=False) if where.get("hostIpAddress") else None
                # What hands out the addresses and leads to the other networks.
                through=network.get("deviceId") or (gateways[0] if network["management"]=="GATEWAY" and len(gateways)==1 else None)
                ref=add("unifi_networks",str(UUID(network["id"])),text(network["name"]) or "VLAN "+str(network["vlanId"]),through,
                    accept(NETWORK,dict(vlan=network["vlanId"],address_range=str(area) if area else "",location=text(site["name"]))))
                if area:
                    ranges.append((area,ref))
            ranges.sort(key=lambda r:-r[0].prefixlen)
            on,loose=plugged(get,site)
            for client in loose:
                ref=digest([LABEL,alias,"unifi_wireless",client["mac"]])
                rows[ref]=dict(ref=ref,provider=LABEL,instance=alias,source="unifi_wireless",external=client["mac"],name=client["name"],given=client["given"],uplink=None,
                               fields=accept(RULES["unifi_wireless"]["attributes"],dict(mac=client["mac"],location=text(site["name"]))))
            for client in pages(get,place+"/clients",filter=WIRED):
                if client["type"]!="WIRED":
                    continue
                mac,address=plain(client["macAddress"]),client.get("ipAddress") or ""
                wired.append(dict(name=tidy(client.get("name")) or mac,mac=mac,address=address,
                    uplink=client["uplinkDeviceId"],port=on.get(mac),
                    network=next((ref for area,ref in ranges if address and ip_address(address) in area),None)))
            ports.update(on)
    macs={row["external"]:ref for ref,row in rows.items() if row["source"]=="unifi_devices"}

    def port(ref,on):
        """Only if both interfaces name the same switch."""
        return on[1] if on and ref and macs.get(on[0])==ref else None
    for row in rows.values():
        row["uplink"]=by_id.get(row["uplink"])
        if row["source"]=="unifi_devices":
            row["port"]=port(row["uplink"],ports.get(row["external"]))
    for client in wired:
        client["uplink"]=by_id.get(client["uplink"])
        client["port"]=port(client["uplink"],client["port"])
    # What a machine is reached by. The preview keeps only those that are in the inventory already.
    for client in wired:
        ref=digest([LABEL,alias,"unifi_clients",client["mac"]])
        rows[ref]=dict(ref=ref,provider=LABEL,instance=alias,source="unifi_clients",external=client["mac"],name=client["name"],
                       fields=accept(RULES["unifi_clients"]["attributes"],dict(mac=client["mac"],address=client["address"])))
    status={source:str(sum(row["source"]==source for row in rows.values())) for source in RULES if source not in LATER}
    status["Wired devices"]=str(len(wired))
    if left_out:
        status["Not adopted, left out"]=str(left_out)
    return list(rows.values()),status,wired


def discover(settings):
    """What a connection offers for sure. What is on a cable or on the Wi-Fi counts only after a comparison with the inventory."""
    rows, status, _ = read(settings)
    return [r for r in rows if r["source"] not in LATER], status


def dots(settings):
    """The records with what this console knows about the cable: the other end, and the network of the address."""
    from attributes import accept
    rows,_,wired=read(settings)
    cards={}
    with opened(settings) as get:
        for site in pages(get,"/v1/sites"):
            cards|=made(get,site)
    by_ref,by_mac={r["ref"]:r for r in rows},{c["mac"]:c for c in wired}

    def add(row):
        cable=by_mac.get(row["external"],{}) if row["source"]=="unifi_clients" else row
        above,network=by_ref.get(cable.get("uplink")),by_ref.get(cable.get("network"))
        more=dict(cable_end=above["external"]+(f"/{cable['port']}" if cable.get("port") else "") if above else "",plugged_into=above["name"]+(f", port {cable['port']}" if cable.get("port") else "") if above else "",network=network["name"] if network else "",**(cards.get(row["external"],{}) if row["source"]=="unifi_clients" else {}))
        # It knows models of its own only, so the maker is certain too.
        if row["source"]=="unifi_clients" and more.get("model"):
            more["maker"]="Ubiquiti"
        return dict(row,fields=row["fields"]|accept(more,more))
    return [add(r) for r in rows if r["source"] not in ("unifi_networks","unifi_wireless")]


CONDITION={"ONLINE":"working","OFFLINE":"problem","CONNECTION_INTERRUPTED":"problem","ISOLATED":"problem"}


def live(settings,wanted):
    """State and load of network devices, and which machines are on a cable or on the Wi-Fi right now."""
    from live import CLOSER,answer,pick
    from reconcile import signals
    # Of the wireless devices only those that a person linked to a CI. Everybody else on the Wi-Fi is nobody's business.
    said,closer,loose={},0,{key:{mac for kind,mac in want["records"] if kind=="unifi_wireless"} for key,want in wanted.items()}
    with opened(settings) as get:
        for site in pages(get,"/v1/sites"):
            place="/v1/sites/"+str(UUID(site["id"]))
            devices={("unifi_devices",plain(d["macAddress"])):d for d in pages(get,place+"/devices") if d["state"] not in NOT_OURS}
            own=[(signals("",dict(mac=d["macAddress"],address=d.get("ipAddress"))),d) for d in devices.values()]
            cables=[(signals("",dict(mac=c["macAddress"],address=c.get("ipAddress"))),c) for c in pages(get,place+"/clients",filter=WIRED)]
            clients={("unifi_clients",plain(c["macAddress"])):c for _,c in cables}
            if any(loose.values()):
                since={plain(c["macAddress"]):c.get("connectedAt") for c in pages(get,place+"/clients",filter=WIRELESS)}
                for key,macs in loose.items():
                    for mac in macs&since.keys():
                        said[key]=answer("working",since[mac],"On the Wi-Fi")
            for key,want in wanted.items():
                device,by=pick(want,devices,own,("unifi_devices",))
                if not device:
                    linked={tuple(r) for r in want["records"]}
                    cable,by=pick(want,clients,cables,("unifi_clients",))
                    if cable and not any(kind=="unifi_devices" for kind,_ in linked):
                        said[key]=answer("working",cable.get("connectedAt"),"On the network",by=by)
                    continue
                readings,notes={},[]
                if device["state"]=="ONLINE" and closer<CLOSER:
                    closer+=1
                    at=place+"/devices/"+str(UUID(device["id"]))
                    now,more=get(at+"/statistics/latest"),get(at)
                    readings={k:round(now[f]) for k,f in (("cpu_percent","cpuUtilizationPct"),("memory_percent","memoryUtilizationPct"),
                                                         ("uptime_seconds","uptimeSec")) if type(now.get(f)) in (int,float)}
                    ports=(more.get("interfaces") or {}).get("ports") or []
                    if ports:
                        notes.append(f"{sum(p.get('state')=='UP' for p in ports)} of {len(ports)} ports in use")
                if device.get("firmwareUpdatable") is True:
                    notes.append("Newer firmware is available")
                if device.get("supported") is False:
                    notes.append("This UniFi version no longer supports it")
                said[key]=answer(CONDITION.get(device["state"],"unknown"),
                                 says="" if device["state"] in CONDITION else device["state"].capitalize().replace("_"," "),readings=readings,notes=notes,by=by)
    # It may sleep or be switched off on purpose, so its absence is said and is no fault.
    for key,macs in loose.items():
        if macs and key not in said:
            said[key]=answer("unknown",says="Not on the Wi-Fi right now")
    return said


def test_connection(settings):
    return saved.test(discover)
