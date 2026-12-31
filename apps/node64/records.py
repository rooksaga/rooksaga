"""What Node64 answers, as records. A reading fact of one source, never a canonical object."""
import json
from pathlib import Path
from urllib.parse import urlsplit

from apps.kit import accept, digest

TOOLS = {
    "node_status": ({}, "node"),
    "monitor64_overview": ({}, "hosts"),
    "proxy_hosts": ({}, "hosts"),
    "dns64_config": ({"part": "records", "limit": 500}, "records"),
}
RULES = json.loads(Path(__file__).with_name("manifest.json").read_text())["discovery"]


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
    import httpx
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
