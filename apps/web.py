"""A tool that is asked over the web, with an address, a short name and a sign-in. What such apps have in common.

An app names the few paths that it may ask for. Everything else is refused here, before a request leaves."""
from contextlib import contextmanager
import hashlib
import ipaddress
import json
import re
import ssl
from urllib.parse import urlsplit

from apps.saved import Saved, Told

ADDRESS = re.compile(r"https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~/-]{0,80})?")
ALIAS = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
MOST = 8_000_000
HOST = re.compile(r"(?:\*\.)?(?=.{1,253}$)[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?(?:\.[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?)*")

# How a program in a container calls the machine under it, or a program the machine it runs on.
SELF = re.compile(r"localhost|127\.[0-9.]+|::1|host\.docker\.internal|172\.17\.0\.1")


def family(value):
    try:
        return "A" if ipaddress.ip_address(value).version == 4 else "AAAA"
    except ValueError:
        return ""


def certificate(address):
    """What the tool shows, without trusting it. No key is sent."""
    url = urlsplit(address)
    return ssl.get_server_certificate((url.hostname,url.port or 443),timeout=8)


def fingerprint(pem):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper()


def trust(pem):
    """Tools at home often issue their own certificate. After a person confirmed it, exactly this one is accepted and no other."""
    context = ssl.create_default_context(cadata=pem or None)
    if pem:
        context.check_hostname = False
        context.verify_flags = (context.verify_flags | ssl.VERIFY_X509_PARTIAL_CHAIN) & ~ssl.VERIFY_X509_STRICT
    return context


class Web(Saved):
    def __init__(self, manifest, paths, send=()):
        """paths: one pattern for everything that may be read. send: the few exact paths that take a sign-in."""
        super().__init__(manifest["id"],manifest["id"].upper()+"_PRIVATE_DIR")
        self.rules = manifest.get("discovery",{})
        self.label, self.fields, self.paths, self.send = manifest["name"], manifest["connect"]["fields"], re.compile(paths), send

    def names(self, alias, source, entries):
        """Names of a name service and what each one leads to. The kind of record follows from the target."""
        rows, many, left = [], {}, 0
        for name,value in sorted(set(entries)):
            name, value = text(name).lower().rstrip("."), text(value).lower().rstrip(".")
            kind = family(value)
            if not HOST.fullmatch(name) or not (kind or HOST.fullmatch(value)):
                left += 1
                continue
            # The same name can lead to several addresses. The name stays the same record when its address changes.
            key = f"{name} {kind or 'CNAME'}"
            many[key] = many.get(key,0)+1
            rows.append(record(self.label,alias,source,key+(f" {many[key]}" if many[key] > 1 else ""),name,dict(type=kind or "CNAME",value=value),self.rules))
        return rows, left

    def website(self, settings, source, key, names, to=("",None,""), kind="proxy", onward=""):
        """A website address and where its requests go: to a machine, or on to another name."""
        names = [n for n in (text(n).lower().rstrip(".") for n in names) if HOST.fullmatch(n)]
        host, port, scheme = to
        host = self.machine(settings,host)
        if not names or not (host or onward):
            return None
        return record(self.label,settings["cluster"],source,key,names[0],dict(domains=", ".join(names),kind=kind,backend=host,port=port,protocol=text(scheme).lower(),redirects_to=text(onward).lower()),self.rules)

    def machine(self, settings, host):
        """Where requests go. What the tool calls itself is the machine on which it runs."""
        host = text(host).lower().strip("[]")
        return urlsplit(settings["endpoint"]).hostname if SELF.fullmatch(host) else host

    def arriving(self, rows, settings, sources):
        """The proxy answers where its own settings are, so visitors of a website arrive at this machine."""
        here = urlsplit(settings["endpoint"]).hostname
        for row in rows:
            if row["source"] in sources and row["fields"].get("backend"):
                row["fields"] = dict(row["fields"],arrives_at=here)
        return rows

    def validate(self, values):
        address, alias = values["endpoint"].strip().rstrip("/"), values["cluster"].strip().lower()
        if not ADDRESS.fullmatch(address) or ".." in address or not ALIAS.fullmatch(alias) or (urlsplit(address).port or 443) > 65535:
            raise ValueError()
        said = {f["key"]:values.get(f["key"],"") for f in self.fields}
        for f in self.fields:
            v = said[f["key"]]
            if not isinstance(v,str) or len(v) > 512 or not v.isprintable() or not (v.strip() or f.get("optional")):
                raise ValueError()
        return dict({k:v.strip() for k,v in said.items()},endpoint=address,cluster=alias,ca="")

    @contextmanager
    def opened(self, settings, **how):
        """Reads what the app may read. Each failure that a person can solve becomes one sentence."""
        import httpx
        with httpx.Client(verify=trust(settings.get("ca")),timeout=how.pop("timeout",10),trust_env=False,follow_redirects=False,**how) as client:
            def ask(path, raw=False, post=None, leave=False, hidden=False, **more):
                # hidden: this part may be closed for the user of the tool. Then there is no answer, and that is no failure.
                # Only a sign-in is sent, and only a sign-in is ended.
                if not (path in self.send if leave or post is not None else self.paths.fullmatch(path)):
                    raise ValueError()
                if leave:
                    client.request("DELETE",settings["endpoint"]+path,**more)
                    return None
                with client.stream("GET" if post is None else "POST",settings["endpoint"]+path,**({} if post is None else dict(json=post)),**more) as r:
                    if r.status_code == 403 and hidden:
                        return None
                    if r.status_code in (401,403):
                        raise Told(f"{self.label} does not accept this sign-in. Check it, or create a new one there.")
                    if r.is_redirect:
                        raise Told(f"{self.label} sends on to another address. Open it in your browser and enter the address that you see then.")
                    if r.status_code == 404:
                        raise Told(f"Something answers there, but not as {self.label} does. Check the address and the version.")
                    if r.status_code == 429:
                        raise Told(f"{self.label} was asked too often. Try again in a few minutes.")
                    r.raise_for_status()
                    got = bytearray()
                    for part in r.iter_bytes():
                        got.extend(part)
                        if len(got) > MOST:
                            raise ValueError()
                if raw:
                    return got.decode("utf-8")
                try:
                    return json.loads(got)
                except ValueError:
                    raise Told(f"Something answers there, but not as {self.label} does. Check the address and the version.") from None
            yield ask


def text(value, most=255):
    """A name in one line, or nothing."""
    return " ".join(str(value).replace("\0","").split())[:most] if isinstance(value,(str,int)) and not isinstance(value,bool) else ""


def listed(value):
    """A name that goes into a list. A comma would make two of it."""
    return re.sub(r"\s*,\s*"," ",text(value))


def record(label, alias, source, key, name, fields, rules):
    """One record in the form that every source uses."""
    from attributes import accept
    from discovery import digest
    if not text(key) or not text(name):
        raise ValueError()
    return dict(ref=digest([label,alias,source,text(key)]),provider=label,instance=alias,source=source,external=text(key),name=text(name),
                fields=accept(rules[source]["attributes"],{k:v for k,v in fields.items() if v not in (None,"")}))
