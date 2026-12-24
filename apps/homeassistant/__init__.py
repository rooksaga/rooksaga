"""Devices from Home Assistant that a person chose. Three fixed questions over its WebSocket, never a command and never a state."""
from collections import Counter
from ipaddress import ip_address
import json
from pathlib import Path
import re
import socket
import ssl
from urllib.parse import urlsplit

from apps.saved import Saved, Told

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
SOURCE = "ha_devices"
RULES = manifest["discovery"]
LEADS = tuple(RULES[SOURCE]["attributes"])
LABEL, THING = "Home Assistant", "home"
WRONG = "Check the address, the short name and the token."
REMOVED = "Delete the token in Home Assistant too."
KEEP = ("chosen",)       # Stays when only the address or the token is replaced.
ONE, WIDE = True, False  # Asked only about devices that a person confirmed, and not on the first page.

saved = Saved("homeassistant","HOMEASSISTANT_PRIVATE_DIR")
key_path, ready, connections, config = saved.key_path, saved.ready, saved.connections, saved.config
conflict, save_key, pause, forget = saved.conflict, saved.save_key, saved.pause, saved.forget

# Everything this app can ask for. None of them says how a device is, or changes one.
USER, DEVICES, AREAS = QUESTIONS = ("auth/current_user","config/device_registry/list","config/area_registry/list")
LIMIT, MOST = 16_000_000, 1000
PHONES = {"mobile_app"}  # They belong to people.
SILENT = "Home Assistant does not answer at this address."
STRANGE = "The answer was not understood. This version of Home Assistant may be too new or too old for this app."
NOTHING = "No device is chosen yet. Open Settings → App Store → Home Assistant and choose the ones you want."


def validate(values):
    address = values["endpoint"].strip().rstrip("/")
    alias = values["cluster"].strip().lower()
    secret = values["secret"].strip()
    if (not re.fullmatch(r"https?://[^\s/?#@\\]+",address) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}",alias)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{20,2048}",secret) or not urlsplit(address).hostname or urlsplit(address).port == 0):
        raise ValueError()
    return dict(endpoint=address,cluster=alias,secret=secret,chosen=[])


def near(url):
    """Without encryption the token would travel readable through the internet, so only a private network is accepted."""
    found = {row[4][0] for row in socket.getaddrinfo(url.hostname,url.port or 80,type=socket.SOCK_STREAM)}
    if not all(ip_address(a.split("%")[0]).is_private for a in found):
        raise Told("Without encryption only an address in your own network is accepted. Use the address that starts with https.")


def ask(settings, *questions):
    """The answers to some of the fixed questions, in one short connection."""
    from websockets.exceptions import InvalidStatus, WebSocketException
    from websockets.sync.client import connect
    if not set(questions) <= set(QUESTIONS):
        raise ValueError()
    url = urlsplit(settings["endpoint"])
    try:
        if url.scheme == "http":
            near(url)
        with connect(f"{'wss' if url.scheme == 'https' else 'ws'}://{url.netloc}/api/websocket",open_timeout=10,close_timeout=2,max_size=LIMIT,proxy=None,
                     user_agent_header=None) as link:
            def heard():
                return json.loads(link.recv(timeout=15))
            if heard()["type"] != "auth_required":
                raise Told(STRANGE)
            link.send(json.dumps(dict(type="auth",access_token=settings["secret"])))
            if heard()["type"] != "auth_ok":
                raise Told("Home Assistant refused the token. Create a new one, and copy it completely.")
            answers = []
            for number,question in enumerate(questions,1):
                link.send(json.dumps(dict(id=number,type=question)))
                told = heard()
                if told.get("id") != number or told.get("success") is not True:
                    raise Told(STRANGE)
                answers.append(told["result"])
            return answers
    except Told:
        raise
    except ssl.SSLCertVerificationError:
        raise Told("The certificate of this address is not trusted. Use the address with a valid certificate.") from None
    except InvalidStatus as exc:
        raise Told(f"There is no Home Assistant at this address. It answered with HTTP {exc.response.status_code}.") from None
    except (KeyError,TypeError,AttributeError,ValueError,RecursionError):
        raise Told(STRANGE) from None
    except (OSError,WebSocketException):
        raise Told(SILENT) from None


def text(value, most=255):
    return " ".join(str(value).replace("\0","").split())[:most] if isinstance(value,(str,int,float)) and not isinstance(value,bool) else ""


def cards(device):
    return {mac for kind,value in device.get("connections") or [] if kind == "mac"
            and re.fullmatch("[0-9a-f]{12}",mac := re.sub("[-:.]","",str(value).lower())) and mac not in ("0"*12,"f"*12)}


def told(device):
    """What Home Assistant knows about a device, in the words of the model."""
    model, number = text(device.get("model")), text(device.get("model_id"))
    return {k:v for k,v in dict(mac=", ".join(":".join(m[i:i+2] for i in range(0,12,2)) for m in sorted(cards(device))),maker=text(device.get("manufacturer")),
        model=f"{model} ({number})" if model and number and number.casefold() not in model.casefold() else model or number,
        serial=text(device.get("serial_number")),version=text(device.get("sw_version"))).items() if v}


def offered(devices, areas, chosen=()):
    """The devices a person can choose from, by ID, and how many entries were left out for which reason."""
    rooms = {a["area_id"]:text(a["name"]) for a in areas}
    known, left, fit = {d["id"]:d for d in devices}, Counter(), {}

    def why_not(d):
        if d.get("parent_device_id"):
            return "Parts of another device"
        if d.get("disabled_by"):
            return "Switched off in Home Assistant"
        if any(i and i[0] in PHONES for i in d.get("identifiers") or []):
            return "Phones and tablets"
        if d.get("entry_type") == "service":
            return "Services, not devices"
        return "" if text(d.get("model")) or text(d.get("model_id")) else "Without a model"
    for d in devices:
        if why := why_not(d):
            left[why] += 1
        else:
            fit[d["id"]] = d
    inside = {i for i,d in fit.items() if d.get("area_id") in rooms}
    # What others are connected through is needed, also if nobody gave it a room.
    inside |= {d["via_device_id"] for i,d in fit.items() if i in inside and d.get("via_device_id") in fit}
    left["Without a room in Home Assistant"] = len(fit)-len(inside)

    # One device stands here once for each integration that knows it. The same network card means the same device.
    groups = []
    for i in sorted(inside):
        macs, same = cards(known[i]), []
        for g in list(groups):
            if g["macs"] & macs:
                same += g["ids"]; macs |= g["macs"]; groups.remove(g)
        groups.append(dict(ids=[*same,i],macs=macs))
    rows, stands_for = {}, {}
    for g in groups:
        first = sorted(g["ids"],key=lambda i:(i not in chosen,-len(told(known[i])),i))
        fields = {}
        for i in first:
            fields = told(known[i]) | fields
        lead = known[first[0]]
        rows[first[0]] = dict(id=first[0],name=text(lead.get("name_by_user")) or text(lead.get("name")) or fields["model"],
                              room=next((rooms[r] for i in first if (r := known[i].get("area_id")) in rooms),""),fields=fields,ids=first)
        stands_for |= {i:first[0] for i in g["ids"]}
    left["Listed more than once"] = len(inside)-len(rows)
    for key,row in rows.items():
        through = next((stands_for[v] for i in row["ids"] if (v := known[i].get("via_device_id")) in stands_for),"")
        row["through"] = through if through != key else ""
    return rows, {k:n for k,n in left.items() if n}


def looked(settings):
    user, devices, areas = ask(settings,*QUESTIONS)
    try:
        # A stored key to a whole house is too much, and it is not needed.
        if user["is_admin"] or user["is_owner"]:
            raise Told("This token belongs to an administrator of Home Assistant. Create a user that is no administrator, and a token for that user.")
        return offered(devices,areas,settings["chosen"])
    except Told:
        raise
    except (KeyError,TypeError,AttributeError,ValueError):
        raise Told(STRANGE) from None


def name_of(alias, key):
    from discovery import digest
    return digest([LABEL,alias,"device",key])


def records(settings, rows):
    from attributes import accept
    alias, chosen = settings["cluster"], [rows[i] for i in settings["chosen"] if i in rows]
    refs = {r["id"]:name_of(alias,r["id"]) for r in chosen}
    return [dict(ref=refs[r["id"]],provider=LABEL,instance=alias,source=SOURCE,external=r["id"],name=r["name"],uplink=refs.get(r["through"]),
                 fields=accept(LEADS,dict(r["fields"],location=r["room"]))) for r in chosen]


def look(settings):
    """For a new connection: that it works, and how many devices there are to choose from."""
    rows, _ = looked(settings)
    return records(settings,rows), {"Devices to choose from":str(len(rows))}


def discover(settings):
    if not settings["chosen"]:
        raise Told(NOTHING)
    rows, _ = looked(settings)
    found = records(settings,rows)
    return found, {"Chosen devices":str(len(found))}


def welcome(rows, status):
    count = status["Devices to choose from"]
    return f"Connected. {count} device{'' if count == '1' else 's'} can be chosen. "+(f"{len(rows)} chosen before stay." if rows else "Nothing is stored about them yet. Choose the ones you want.")


def choices(settings):
    """The list a person chooses from. It is shown and not stored."""
    rows, left = looked(settings)
    return [dict(id=r["id"],name=r["name"],room=r["room"],what=" ".join(r["fields"][k] for k in ("maker","model") if r["fields"].get(k)),through=r["through"],
                 chosen=r["id"] in settings["chosen"]) for r in sorted(rows.values(),key=lambda r:(r["name"].casefold(),r["id"]))], left


def choose(settings, wanted, kept=()):
    """The settings with a new choice. What a chosen device is connected through comes along, and what the inventory uses stays."""
    rows, _ = looked(settings)
    if len(wanted) > MOST or not set(wanted) <= rows.keys():
        raise Told("A device of this list is no longer there. Open the list again.")
    found, new = set(), [*wanted,*(i for i in settings["chosen"] if i in kept)]
    while new:
        key = new.pop()
        if key not in found:
            found.add(key)
            if key in rows and rows[key]["through"]:
                new.append(rows[key]["through"])
    return dict(settings,chosen=sorted(found))


def live(settings, wanted):
    """How many devices a bridge or gateway carries. Not how they are: that would show how people live."""
    from live import answer
    devices, areas = ask(settings,DEVICES,AREAS)
    known, rooms, said = {d["id"]:d for d in devices}, {a["area_id"]:text(a["name"]) for a in areas}, {}
    for key,want in wanted.items():
        mine = {external for source,external in want["records"] if source == SOURCE}
        if not mine:
            continue
        if not mine & known.keys():
            said[key] = answer("noted",says="No longer listed there")
            continue
        behind = Counter(rooms.get(d.get("area_id"),"no room") for d in devices if d.get("via_device_id") in mine and not d.get("disabled_by"))
        total = sum(behind.values())
        said[key] = answer("noted",says=f"{total} device{'' if total == 1 else 's'} connected through it" if total else "Listed there",
                           notes=[", ".join(f"{room} {n}" for room,n in sorted(behind.items(),key=lambda b:(-b[1],b[0])))] if total else [])
    return said


def test_connection(settings):
    return saved.test(look)
