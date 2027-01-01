"""Can Rooksaga reach a tool? The name, the port and the answer, one after the other. The first that fails is the one to repair.

Rooksaga runs in a container. It has a small network of its own and reaches everything else through the server under it. Most
failures come from that, and the tool cannot say so because nothing arrives there. Only the address of a saved connection is
asked, and nothing is stored."""
import errno
from ipaddress import ip_address, ip_network
from pathlib import Path
import re
import socket
from urllib.parse import urlsplit

from apps.saved import Told
from core import appstate
from core.rights import manager

STEPS = {"name":"The name","port":"The port","answer":"The answer"}
PATIENCE, MOST = 4, 4
HERE = re.compile(r"localhost|127\.[0-9.]+|::1",re.I)
LOCAL = "“localhost” means the container in which Rooksaga runs, not your server. Enter the address of the server, for example 192.0.2.10."
MDNS = "Names that end in .local do not work in a container. Enter the IP address, or a name from your DNS server."
# The first message of SNMP version 3. Every device answers it with its number, and it holds no user and no password.
WHO = bytes.fromhex("303a020103300f02024a69020300ffe30401040201030410300e0400020100020100040004000400301204000400a00c020237f00201000201003000")


def place(endpoint, udp=None):
    """host and port of what a person entered as the address."""
    if "://" in endpoint:
        url = urlsplit(endpoint)
        return url.hostname, url.port or (443 if url.scheme == "https" else 80)
    host, _, port = endpoint.partition(":")
    return host, int(port or udp)


def networks():
    """The networks that the container is in itself. Nothing in them is a machine at home."""
    found = []
    try:
        for line in Path("/proc/net/route").read_text().splitlines()[1:]:
            _, to, gate, _, _, _, _, mask, *_ = line.split()
            to, gate, mask = (int.from_bytes(bytes.fromhex(v),"little") for v in (to,gate,mask))
            if mask and not gate:
                found.append(ip_network((to,bin(mask).count("1"))))
    except (OSError,ValueError):
        pass
    return found


def named(host, port):
    """(addresses, what is wrong)"""
    try:
        return list(dict.fromkeys(a[4][0] for a in socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)))[:MOST], ""
    except UnicodeError:
        return [], f"{host} is no valid name."
    except socket.gaierror as e:
        if host.lower().endswith(".local"):
            return [], MDNS
        if e.errno == socket.EAI_AGAIN:
            return [], f"No DNS server could say where {host} is. Check the DNS server of the server that Rooksaga runs on, or enter the IP address."
        return [], f"The name {host} leads to no address. Check the spelling, or enter the IP address."


def knock(ip, port, udp):
    """open, refused, away, silent. A UDP port says nothing by itself, so there silence proves nothing."""
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    with socket.socket(family,socket.SOCK_DGRAM if udp else socket.SOCK_STREAM) as s:
        s.settimeout(PATIENCE)
        try:
            s.connect((ip,port))
            if udp:
                s.send(WHO)
                s.recv(2000)
            return "open"
        except ConnectionRefusedError:
            return "refused"
        except TimeoutError:
            return "silent"
        except OSError as e:
            return "away" if e.errno in (errno.ENETUNREACH,errno.EHOSTUNREACH,errno.EADDRNOTAVAIL) else "silent"


def closed(how, host, ip, port, udp, label):
    """The sentence for a person: what it means, and what to do."""
    kind = "UDP" if udp else "TCP"
    if HERE.fullmatch(host):
        return LOCAL
    if any(ip_address(ip) in n for n in networks()):
        return (f"{ip} lies in the small network that Docker made for Rooksaga, so the question never leaves the server. If this is an address of your own network, "
                "Docker needs another range. The installation guide shows the lines for it under “Addresses”.")
    if how == "refused":
        return f"{ip} answers, but nothing is open on {kind} port {port}. Check the port, and whether {label} runs there."
    allow = f"A firewall has to let the server of Rooksaga through to {ip}, {kind} port {port}."
    if how == "away":
        return f"There is no way from the server to {ip}. The machine is off, or its network is not connected. {allow}"
    return f"{ip} says nothing on {kind} port {port}. The machine is off, or a firewall is in between. {allow}"


def outside(app, endpoint):
    """The first two steps: (what is known, whether the way is open). None for a UDP port that said nothing."""
    udp, label = getattr(app,"UDP",None), getattr(app,"LABEL",app.manifest["name"])
    host, port = place(endpoint,udp)
    ips, wrong = named(host,port)
    if wrong:
        return [dict(step="name",ok=False,says=wrong)], False
    known = [dict(step="name",ok=True,says=f"{host} is an address already." if ips == [host] else f"{host} leads to {', '.join(ips)}.")]
    order = ("open","refused","silent","away")
    ip, how = min(((ip,knock(ip,port,udp)) for ip in ips),key=lambda x:order.index(x[1]))
    if how == "open":
        return known+[dict(step="port",ok=True,says=f"{'UDP' if udp else 'TCP'} port {port} on {ip} is open.")], True
    wrong = dict(step="port",ok=False,says=closed(how,host,ip,port,udp,label))
    return known+[wrong], None if udp and how == "silent" else False


def why(app, settings, otherwise):
    """For a connection that could not be saved: the reason, if it lies on the way there. Otherwise what is known already."""
    try:
        host, _ = place(settings["endpoint"],getattr(app,"UDP",None))
        known, open_ = outside(app,settings["endpoint"])
    except (KeyError,TypeError,ValueError,OSError):
        return otherwise
    if open_ is False:
        return f"Cannot reach {getattr(app,'LABEL',app.manifest['name'])}. {known[-1]['says']}"
    return f"{otherwise} {LOCAL}" if HERE.fullmatch(host) else otherwise


def refused(app, code):
    """What the number means with which a tool refuses. The guides of the apps know these sentences, see guide.json."""
    label = getattr(app,"LABEL",app.manifest["name"])
    return {401:f"{label} answers, but does not accept the sign-in. Create a new key there and enter it here.",
            403:f"{label} accepts the sign-in, but it may not read. A permission is missing there."}.get(code,f"{label} answers with the error {code}.")


def answer(app, settings):
    """(ok, sentence). The same question that Discovery asks, or the test of the app if it has no records."""
    import httpx
    label = getattr(app,"LABEL",app.manifest["name"])
    try:
        if hasattr(app,"connections") and hasattr(app,"discover"):
            count = len(app.discover(settings)[0])
            return True, f"{label} answers. {count} {'record is' if count == 1 else 'records are'} visible."
        return True, app.test_connection({})
    except Told as e:
        return False, str(e)
    except httpx.HTTPStatusError as e:
        return False, refused(app,e.response.status_code)
    except httpx.TimeoutException:
        return False, f"The way is open, but {label} did not answer in time. Try again, or look whether the machine is busy."
    except httpx.ConnectError as e:
        if "CERTIFICATE" in str(e):
            return False, "The way is open, but the certificate is not trusted. It has ended, it belongs to another name, or the tool made it itself."
        return False, f"The way is open, but {label} ended the conversation. Check whether the address begins with http or https."
    except Exception:
        return False, f"Something answers there, but not as {label} does. Check the address and the version."


def places(app):
    """The connections that have an address of their own: (name, address, settings)."""
    if not app.ready():
        return []
    if hasattr(app,"connections"):
        return [(alias,c["endpoint"],c) for alias,c in app.connections().items()]
    if hasattr(app,"origin"):
        return [("",app.origin(),{})]
    if hasattr(app,"config"):
        return [("",c.get("repository",""),c) for c in [app.config()] if c.get("repository")]
    return []


def tried(app, alias):
    """All three steps for one saved connection. None if there is none with this name."""
    found = next(((at,c) for name,at,c in places(app) if name == alias),None)
    if not found:
        return None
    known, open_ = outside(app,found[0])
    if open_ is not False:
        ok, says = answer(app,found[1])
        if ok:
            # A silent UDP port is open after all, if an answer came.
            known[-1] = dict(step="port",ok=True,says=known[-1]["says"] if open_ else "The port is open, because an answer came.")
            known.append(dict(step="answer",ok=True,says=says))
        elif open_:
            known.append(dict(step="answer",ok=False,says=says+(" "+LOCAL if HERE.fullmatch(place(found[0],getattr(app,"UDP",None))[0]) else "")))
        elif not known[-1]["says"].startswith(says):
            known[-1]["says"] += " "+says
    done = {s["step"] for s in known}
    return [dict(s,title=STEPS[s["step"]]) for s in known]+[dict(step=k,ok=None,title=t,says="Not tried, because the step before did not work.") for k,t in STEPS.items() if k not in done]


def register_reach(store, identity):
    from fastapi import Depends, HTTPException
    from fastapi.responses import FileResponse
    from pydantic import BaseModel, ConfigDict, Field

    class Which(BaseModel):
        model_config = ConfigDict(extra="forbid",strict=True)
        connection: str = Field(max_length=63)

    @store.get("/reach.js")
    def script(user=Depends(identity)):
        return FileResponse("reach.js",media_type="text/javascript")

    @store.post("/apps/{key}/reach")
    def reach(key:str,body:Which,user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        steps = tried(appstate.REGISTRY[key],body.connection) if key in appstate.REGISTRY else None
        if steps is None:
            raise HTTPException(404,"This connection does not exist any more. Refresh the page.")
        return {"steps":steps,"reached":all(s["ok"] for s in steps)}
