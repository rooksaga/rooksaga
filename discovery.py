"""Read-only adapters emit source-specific facts, never canonical objects."""
import hashlib
import json
import os
from urllib.parse import urlsplit
import httpx
from apps import node64
from attributes import accept
from model.validate import CATALOG

TOOLS = {
    "node_status": ({}, "node"),
    "monitor64_overview": ({}, "hosts"),
    "proxy_hosts": ({}, "hosts"),
    "dns64_config": ({"part": "records", "limit": 500}, "records"),
}
RULES = node64.manifest["discovery"]
DEFAULTS = {k: CATALOG["classes"][rule["class"]]["label"] for k, rule in RULES.items()}
FEEDS = {k:"Node64 / " + rule["feed"] for k, rule in RULES.items()}


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def normalize(tool, data, origin):
    def emit(source, key, name, fields):
        if not key or not name:
            raise ValueError()
        ref = digest(["Node64", origin, source, str(key)])
        return {"ref": ref, "provider": "Node64", "instance": origin, "source": source,
                "external": str(key), "name": str(name)[:255],
                "fields": accept(RULES[source]["attributes"], fields)}

    if tool == "node_status":
        obj = data["node"]
        yield emit("node", "self", obj.get("name") or obj["hostname"],
                   {k: obj.get(k) for k in ("hostname", "version", "location")})
        for mod in data.get("modules", []):
            yield emit("modules", mod.get("id") or mod["name"], mod["name"],
                       {k: mod.get(k) for k in ("version", "enabled", "running")})
        return
    for obj in data[TOOLS[tool][1]] or []:
        if tool == "monitor64_overview":
            yield emit("hosts", obj["id"], obj["name"],
                       {k: obj.get(k) for k in ("address", "kind", "group")})
        elif tool == "proxy_hosts":
            names = obj.get("names") or []
            if not names:
                continue
            fields = {"domains": ", ".join(names), "kind": obj.get("kind")}
            target = urlsplit(obj.get("target") or "")
            if target.hostname and not target.username:
                fields.update(backend=target.hostname, port=target.port, protocol=target.scheme)
            elif obj.get("kind") == "redirect" and isinstance(obj.get("redirect_target"), str):
                # A plain name or a whole address. Only the name says where visitors go.
                onward = obj["redirect_target"]
                fields["redirects_to"] = urlsplit(onward if "://" in onward else "//" + onward).hostname
            yield emit("routes", obj["id"], names[0], fields)
        elif tool == "dns64_config" and obj["type"] in ("A", "AAAA", "CNAME"):
            yield emit("records", obj["id"], obj["name"],
                       {k: obj.get(k) for k in ("type", "value", "ttl")})


def through(call, data, batch):
    """Which websites a content network answers for. Without an answer, what is known stays."""
    try:
        result = call("tools/call", {"name": "proxy_config", "arguments": {"part": "online"}}, 90)
        told = result.get("structuredContent") or json.loads(result["content"][0]["text"])
        served = {}
        for n in told["names"] or []:
            served.setdefault(str(n["host_id"]),set()).add(str(n["name"]))
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        served = None
    for row in batch:
        if served is None:
            row["unread"] = True
        elif row["external"] in served:
            row["fields"].update(accept(["cdn"], {"cdn": "CDN64"}))
            row["behind"] = ", ".join(sorted(served[row["external"]]))


def discover():
    key = node64.key_path()
    token = key.read_text() if key.is_file() else os.getenv("NODE64_MCP_TOKEN")
    if not token or not node64.ready():
        raise ValueError()
    rows, status = {}, {}
    with httpx.Client(base_url=node64.origin(), trust_env=False, timeout=8) as client:
        call = node64.session(client, token)
        for i, (tool, (args, _)) in enumerate(TOOLS.items(), 2):
            try:
                result = call("tools/call", {"name": tool, "arguments": args}, i)
                data = result.get("structuredContent") or json.loads(result["content"][0]["text"])
                batch = list(normalize(tool, data, node64.origin()))
                if tool == "proxy_hosts":
                    through(call, data, batch)
                for row in batch:
                    rows[row["ref"]] = row
                status[tool] = str(len(batch)) + (" (partial)" if data.get("truncated") else "")
            except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                status[tool] = "Unavailable · check permissions or response format"
    return list(rows.values()), status
