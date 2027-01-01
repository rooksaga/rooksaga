"""Licences, end date and mail domains from Zoho Mail. It only reads, and it never asks for a person.

Zoho gives access in three steps: a person makes a client and a code there, the code is exchanged for a lasting key once, and the
key opens Zoho for an hour at a time. Only the client and the lasting key are kept."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

from apps.saved import Saved, Told
from apps.web import HOST, text

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
LABEL, THING = manifest["name"], "Zoho Mail account"
WRONG = "Check the address, the short name, the organization ID, the client and the code. The address is the one of your mailbox, such as https://mail.zoho.eu."
REMOVED = "Delete the client at the Zoho API console too. Your mailboxes are not affected."
# Each data centre has its own accounts. Nothing else is ever asked.
CENTRES = ("zoho.com","zoho.eu","zoho.in","zoho.com.au","zoho.jp","zohocloud.ca","zoho.com.cn","zoho.ae","zoho.sa")
READINGS = {"plan":("Licences and end date","mailadmin","subscriptionInfo","ZohoMail.organization.subscriptions.READ"),
            "domains":("Mail domains","mail","domains","ZohoMail.organization.domains.READ")}
MOST = 2_000_000
ODD = "Zoho answered in another way than it documents."
# An access is valid for an hour, and Zoho gives out only a few at a time.
OPEN, HOUR = {}, 3000
# Zoho documents one value for MX only. Whatever is not known here says nothing.
MX = {"enabled":True,"verified":True,"valid":True,"active":True,"success":True,"true":True,"disabled":False,"expired":False,"failed":False,"invalid":False,"false":False}

own = Saved("zohomail","ZOHOMAIL_PRIVATE_DIR")
key_path, ready, connections, config = own.key_path, own.ready, own.connections, own.config
conflict, save_key, pause, forget = own.conflict, own.save_key, own.pause, own.forget


def server(kind, centre):
    return f"https://{kind}.{centre}"


def validate(values):
    name = (urlsplit(values["endpoint"].strip()).hostname or "").lower()
    centre = next((c for c in CENTRES if name == c or name.endswith("."+c)),None)
    alias, number = values["cluster"].strip().lower(), values["organization"].strip()
    said = {k:values[k].strip() for k in ("client","secret","code")}
    if not centre or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}",alias) or not re.fullmatch(r"[0-9]{1,24}",number) or not all(re.fullmatch(r"[A-Za-z0-9._-]{8,400}",v) for v in said.values()):
        raise ValueError()
    return dict(said,endpoint=f"https://mail.{centre}/organization/{number}",centre=centre,organization=number,cluster=alias,ca="")


def answer(client, method, url, **more):
    """Status and body. A body is read here and never repeated to anybody."""
    with client.stream(method,url,**more) as r:
        got = bytearray()
        for part in r.iter_bytes():
            got.extend(part)
            if len(got) > MOST:
                raise ValueError()
        try:
            body = json.loads(got)
        except ValueError:
            body = None
        return r.status_code, body if isinstance(body,dict) else {}


def allowed(client, settings, **grant):
    """Asks Zoho for access, with the code of a person or with the lasting key."""
    status, said = answer(client,"POST",server("accounts",settings["centre"])+"/oauth/v2/token",
                          data=dict(client_id=settings["client"],client_secret=settings["secret"],**grant))
    if status == 429 or said.get("error") == "Access Denied":
        raise Told("Zoho was asked too often. Try again in ten minutes.")
    if said.get("error") in ("invalid_client","invalid_client_secret"):
        raise Told("Zoho does not know this client. Check the client ID, the client secret, and whether the address belongs to the data centre where you created it.")
    if said.get("error"):
        raise Told("Zoho does not accept this code. It is valid for a few minutes and only once. Generate a new one and enter it at once." if "code" in grant else
                   "Zoho does not accept the saved access any more. Generate a new code there and connect again.")
    if status != 200 or not isinstance(said.get("access_token"),str):
        raise Told("Zoho does not answer as expected. Try again later.")
    return said


def mark(settings):
    return hashlib.sha256((settings["client"]+" "+settings["token"]).encode()).hexdigest()


def access(client, settings):
    known = OPEN.get(mark(settings))
    if not known or known[1] < time.monotonic():
        said = allowed(client,settings,grant_type="refresh_token",refresh_token=settings["token"])
        known = OPEN[mark(settings)] = said["access_token"], time.monotonic()+HOUR
    return known[0]


def opened():
    import httpx
    return httpx.Client(timeout=15,trust_env=False,follow_redirects=False)


def whole(value):
    """A count, however Zoho writes it. None if it is no count."""
    value = str(value).strip() if isinstance(value,(int,str)) and not isinstance(value,bool) else ""
    return int(value) if re.fullmatch(r"[0-9]{1,9}",value) else None


def plan(data):
    """What is paid. A number in use only if it is smaller: Zoho calls that field “purchased”, but shows fewer than were bought."""
    rows = [r for r in data["addOns"] if isinstance(r,dict) and text(r.get("PLANNAME"),80)]
    plans = [dict(name=text(r["PLANNAME"],80),paid=paid,used=used if used is not None and used < paid else None)
             for r in rows if (paid := whole(r.get("PROPVALUE"))) is not None for used in (whole(r.get("ALLOTEDUSER")),)]
    ends, at = None, str(data.get("expiryTime") or "").strip()
    if re.fullmatch(r"[0-9]{12,14}",at):
        day = datetime.fromtimestamp(int(at)/1000,timezone.utc).date()
        ends = day.isoformat() if 2000 <= day.year <= 2100 else None
    if not plans and not ends:
        raise ValueError()
    return dict(plans=plans[:20],ends=ends)


def domains(data):
    """The domains and their records. Zoho also names who confirmed a domain. That is dropped here."""
    found = {}
    for r in data["domainVO"]:
        name = text(r.get("domainName")).lower().rstrip(".")
        if HOST.fullmatch(name):
            found[name] = dict(name=name,verified=r.get("verificationStatus") is True,mx=MX.get(text(r.get("mxstatus")).lower()) if not isinstance(r.get("mxstatus"),bool) else r["mxstatus"],
                               **{k:r[k+"status"] if isinstance(r.get(k+"status"),bool) else None for k in ("spf","dkim")})
    return dict(domains=[found[k] for k in sorted(found)][:500])


def subscription(settings):
    """Each reading on its own: what it says, or one sentence why there is nothing. One can work without the other."""
    import httpx
    result = {}
    with opened() as client:
        sign = {"Authorization":"Zoho-oauthtoken "+access(client,settings)}
        for part,(_,kind,path,scope) in READINGS.items():
            body, problem = None, ""
            try:
                status, said = answer(client,"GET",f"{server(kind,settings['centre'])}/api/organization/{settings['organization']}/{path}",headers=sign)
                data = said.get("data")
                code = data.get("errorCode") if isinstance(data,dict) else ""
                if status == 200 and isinstance(data,dict) and not code:
                    body = (plan if part == "plan" else domains)(data)
                elif status == 403 or isinstance(code,str) and "SCOPE" in code:
                    problem = f"Not allowed. Generate a new code with the scope {scope} and connect again. The person who does it has to be an administrator of the organization."
                elif status == 401:
                    OPEN.pop(mark(settings),None)
                    problem = "Zoho did not accept the access. It is tried again."
                elif status == 429:
                    problem = "Zoho was asked too often. It is tried again."
                elif status in (400,404):
                    problem = "Not offered. Check the organization ID. If it is right, your plan does not have this, and you enter it by hand."
                else:
                    problem = "Could not be reached. It is tried again."
            except (httpx.HTTPError,OSError):
                problem = "Could not be reached. It is tried again."
            except (ValueError,KeyError,TypeError,AttributeError,OverflowError,RecursionError):
                problem = ODD
            result[part] = dict(body=body,problem=problem)
    return result


def told(said):
    """One sentence for each reading."""
    return [f"{title}: "+(said[part]["problem"] or "works.") for part,(title,*_) in READINGS.items()]


def discover(settings):
    """Tries both readings. A code is exchanged for the lasting key first, and is not kept."""
    code = settings.pop("code","")
    if code:
        with opened() as client:
            said = allowed(client,settings,grant_type="authorization_code",code=code)
        if not isinstance(said.get("refresh_token"),str):
            raise Told("Zoho gave no lasting access. Generate the code under Self Client, not under another kind of client.")
        settings["token"] = said["refresh_token"]
        OPEN[mark(settings)] = said["access_token"], time.monotonic()+HOUR
    said = subscription(settings)
    if all(r["problem"] for r in said.values()):
        raise Told("Nothing was saved. "+" ".join(told(said))+" This code is used up, so generate a new one for the next try.")
    return [dict(ref=s,name=s) for s in told(said)], {}


def welcome(rows):
    return "Connected. "+" ".join(r["name"] for r in rows)+" You see it on the page of the contract that pays for it, under Inventory, Contracts. If that contract is not clear, you are asked under My tasks."


def test_connection(settings):
    import httpx
    lines, failed = [], 0
    for alias,saved in connections().items():
        try:
            lines.append(f"{alias}: "+("paused." if saved.get("paused") else " ".join(told(subscription(saved)))))
        except Told as exc:
            failed += 1
            lines.append(f"{alias}: {exc}")
        except (httpx.HTTPError,OSError,ValueError,TypeError,KeyError,RecursionError):
            failed += 1
            lines.append(f"{alias}: could not be reached.")
    if failed and failed == len(lines):
        raise Told(" ".join(lines))
    return " ".join(lines)
