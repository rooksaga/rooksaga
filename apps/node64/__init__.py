"""Read-only, operator-bound Node64 checks. Do not expose raw node data."""
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from apps.kit import ConnectError, answer, pick, recent, row, signals, vault
from apps.node64.records import TOOLS, normalize, through

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())


def origin():
    import httpx
    url = os.getenv("NODE64_URL", "").rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?", url):
        return ""
    try:
        return str(httpx.URL(url))
    except httpx.InvalidURL:
        return ""


def ready():
    return bool(origin())


def private():
    """What may never be repeated: the address of the server and the saved key."""
    return {origin(),origin().split("//")[-1],vault.text(key_path()) or ""}


def session(client, token):
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json, text/event-stream"}

    def call(method, params, number=None):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if number is not None:
            body["id"] = number
        response = client.post("/mcp", headers=headers, json=body)
        response.raise_for_status()
        if number is None:
            return
        data = response.json()
        if not isinstance(data, dict) or data.get("id") != number or "error" in data:
            raise ValueError()
        result = data["result"]
        if not isinstance(result, dict) or result.get("isError"):
            raise ValueError()
        return result

    init = call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "Rooksaga", "version": "0.1"}}, 1)
    if init["protocolVersion"] not in ("2025-06-18", "2025-11-25", "2025-03-26"):
        raise ValueError()
    headers["MCP-Protocol-Version"] = init["protocolVersion"]
    call("notifications/initialized", {})
    return call


def check_mcp(client, token):
    call = session(client, token)
    result = call("tools/call", {"name": "node_status", "arguments": {}}, 2)
    data = result.get("structuredContent")
    if not data:
        data = json.loads(result["content"][0]["text"])
    if not isinstance(data, dict) or not isinstance(data.get("node"), dict):
        raise ValueError()
    node = data["node"]
    parts = ["Node64 connected"]
    version = node.get("version")
    if isinstance(version, str) and re.fullmatch(r"v?[0-9.]{1,24}", version):
        parts.append("version " + version)
    uptime = node.get("uptime_seconds")
    if type(uptime) is int and uptime >= 0:
        parts.append(f"up {uptime // 3600}h {uptime % 3600 // 60}m")
    modules = data.get("modules")
    if isinstance(modules, list):
        enabled = sum(isinstance(m, dict) and m.get("enabled") is True for m in modules)
        parts.append(f"{enabled} modules enabled")
    return " · ".join(parts)


def test_connection(settings):
    import httpx
    saved = vault.text(key_path()) if ready() else None
    if saved is not None:
        return verify_key(saved)
    if not ready():
        raise ValueError()
    with httpx.Client(base_url=origin(), trust_env=False, follow_redirects=False, timeout=8) as client:
        response = client.get("/api/health")
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or data.get("status") != "ok":
            raise ValueError()
        version = data["version"]
        if not isinstance(version, str) or not re.fullmatch(r"[vV]?\d+(?:\.\d+){1,3}(?:[-+][\w.-]+)?", version):
            raise ValueError()
        token = os.getenv("NODE64_MCP_TOKEN", "").strip()
        if token:
            check_mcp(client, token)
        return f"Node64 {version} is healthy. " + (
            "MCP node status verified." if token else "MCP is not configured.")


def key_path():
    import hashlib
    binding = [origin(), os.environ["APP_STORE_TENANT"], os.environ["APP_STORE_ADMIN"]]
    name = hashlib.sha256(json.dumps(binding).encode()).hexdigest()
    return Path(os.getenv("NODE64_PRIVATE_DIR", "/var/lib/muninn-private")) / name


def save_key(value):
    vault.write(key_path(), value)


def verify_key(value):
    import httpx
    with httpx.Client(base_url=origin(), trust_env=False, follow_redirects=False, timeout=8) as client:
        return check_mcp(client, value)


def card():
    """What an administrator sees of the connection. The key itself never leaves."""
    return dict(endpoint=origin() + "/mcp", has_key=vault.text(key_path()) is not None)


def connect(values):
    """Checks a submitted key at the approved address. The address itself is set by whoever runs the server."""
    import httpx
    if values is None or not ready():
        raise ConnectError(422, "Configure the approved Node64 address first")
    endpoint = values.get("endpoint")
    token = values.get("token")
    if (not isinstance(endpoint, str) or
            endpoint.rstrip("/") not in (origin() + "/mcp", origin().replace("https:", "http:") + "/mcp")):
        raise ConnectError(422, "Use the approved Node64 address ending in /mcp")
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,1024}", token):
        raise ConnectError(422, "Enter a valid MCP key")
    try:
        message = verify_key(token)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        raise ConnectError(502, f"Node64 returned HTTP {code}. Check network access, MCP and Node permission. Key not saved.") from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, OSError, OverflowError, RecursionError):
        raise ConnectError(502, "Cannot verify Node64 MCP. Check HTTPS and Node permission. Key not saved.") from None
    return message, True, lambda: save_key(token)


def discover(settings):
    """Read-only. Each tool that can be asked gives its records, the others say that they cannot."""
    import httpx
    token = vault.text(key_path()) or os.getenv("NODE64_MCP_TOKEN")
    if not token or not ready():
        raise ValueError()
    rows, status = {}, {}
    with httpx.Client(base_url=origin(), trust_env=False, timeout=8) as client:
        call = session(client, token)
        for i, (tool, (args, _)) in enumerate(TOOLS.items(), 2):
            try:
                result = call("tools/call", {"name": tool, "arguments": args}, i)
                data = result.get("structuredContent") or json.loads(result["content"][0]["text"])
                batch = list(normalize(tool, data, origin()))
                if tool == "proxy_hosts":
                    through(call, data, batch)
                for row in batch:
                    rows[row["ref"]] = row
                status[tool] = str(len(batch)) + (" (partial)" if data.get("truncated") else "")
            except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
                status[tool] = "Unavailable · check permissions or response format"
    return list(rows.values()), status


def dots(_):
    """The same records. A machine can have many names, so each name says for itself whether a content network is in front."""
    rows, here = discover(_)[0], urlsplit(origin()).hostname
    for row in rows:
        # The proxy is part of the server that was asked, so visitors arrive at its address.
        if row["source"] == "routes" and row["fields"].get("backend") and here:
            row["fields"]["arrives_at"] = here
        if row.get("behind"):
            row["fields"]["cdn_domains"] = row["behind"]
        if row.get("unread"):
            row["silent"] = ["cdn_domains"]
    checked([row for row in rows if row["source"] == "hosts"])
    return rows


def checked(rows):
    """Which containers Monitor64 looks at on each machine: those of its Docker access, and those that a local check with
    the name "Containers" lists as its values. A machine that is not told keeps what is known."""
    import httpx
    if not rows:
        return
    token = vault.text(key_path()) or os.getenv("NODE64_MCP_TOKEN", "")
    try:
        with httpx.Client(base_url=origin(), trust_env=False, follow_redirects=False, timeout=8) as client:
            ask = session(client, token)
            for i, row in enumerate(rows, 2):
                try:
                    answer = ask("tools/call", {"name": "monitor64_host", "arguments": {"host": row["external"]}}, i)
                    names = inside((answer.get("structuredContent") or json.loads(answer["content"][0]["text"])).get("services") or [])
                    if names:
                        row["fields"]["watched_containers"] = ", ".join(names)
                except (KeyError, TypeError, ValueError, AttributeError, IndexError):
                    row["silent"] = ["watched_containers"]
    except (httpx.HTTPError, OSError, KeyError, TypeError, ValueError, AttributeError):
        for row in rows:
            if "watched_containers" not in row["fields"]:
                row["silent"] = ["watched_containers"]


def inside(services):
    names = set()
    for s in services:
        called = str((s.get("untrusted") or {}).get("name") or "")
        if s.get("vanished"):
            continue
        if s.get("kind") == "ctr":
            names.add(called)
        elif s.get("kind") == "local" and called.casefold() == "containers":
            names |= {str(m["name"]) for m in s.get("metrics") or [] if m.get("name")}
    return sorted(n for n in names if NAME.fullmatch(n))


# How a container can be called. Anything else is no name.
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
ALERTS = True    # It calls somebody, so it has to know when something is meant to be off.
HEALTH = {"ok":"working", "warn":"warning", "crit":"problem"}


def nothing_measured(host, problems):
    """In its own maintenance Monitor64 does not say that a host is unreachable. Then every single value is unknown instead."""
    count = host.get("services")
    return type(count) is int and count > 0 and len(problems) >= .9*count and all(p.get("state") == "unknown" for p in problems) \
        and not any(type(host.get(k)) in (int, float) for k in ("cpu_percent", "ram_percent"))


ASKED = 6       # So many hosts at once are asked for the reason of their colour.
GUESTS = ("vm", "ct", "lxc")    # Machines on a host. Each one is a thing of its own.
MEASURED = ("temp", "fan")      # Gone after a restart or a repair, while the part that they belong to still answers.


def gone(p):
    """Monitor64 saw it once and does not find it any more: removed on purpose, or lost."""
    return p.get("state") == "unknown" and str((p.get("untrusted") or {}).get("detail") or "").startswith("gone since ")


def beside(open_):
    """The problems that say nothing about the host itself, and what to tell about them. Their names stay in the tool."""
    kind = lambda p: str(p.get("service_key") or "").partition(":")[0]
    guests, values = [p for p in open_ if kind(p) in GUESTS], [p for p in open_ if kind(p) in MEASURED and gone(p)]
    lines = []
    for words, one, rows in (("Reports a problem of", "machine", [p for p in guests if not gone(p)]), ("No longer finds", "machine", [p for p in guests if gone(p)]), ("No longer finds", "sensor", values)):
        if count := sum(not p.get("acknowledged") for p in rows):
            lines.append(f"{words} {count} {one if count == 1 else one+'s'}" + (" on it" if one == "machine" else ""))
    return guests + values, lines


def judged(host, by, problems, opened=None):
    """What Monitor64 says about one host."""
    if host.get("paused"):
        return answer("unknown", says="Not watched", notes=["Monitoring is paused for it"], by=by)
    open_ = sorted((p for p in problems if p.get("host_id") == host["id"]), key=lambda p: (p["state"] != "crit", p.get("since") or "~"))
    # Somebody looked at these there and said so. They are still told, but they need nobody any more.
    aside, lines = beside(open_)
    rest = [p for p in open_ if not p.get("acknowledged") and p not in aside]
    silent = bool(host.get("unreachable")) or any(p.get("unreachable") for p in open_) or nothing_measured(host, open_)
    # Not every problem says since when. The others still count.
    since = min((p["since"] for p in (open_ if silent else rest) if p.get("since")), default=None)
    if silent and opened and opened.get(host["id"]):
        since = opened[host["id"]]
    notes = [] if silent else [f"{host['services']} things checked"] if type(host.get("services")) is int else []
    notes += [] if silent else lines
    if silent and any(p.get("acknowledged") for p in open_):
        notes.append("Acknowledged there")
    if host.get("unread"):
        notes.append("Its reason could not be read just now")
    known = bool(host.get("maintenance") or any(p.get("in_maintenance") for p in open_) or nothing_measured(host, open_))
    if host.get("maintenance") or any(p.get("in_maintenance") for p in open_):
        notes.append("In maintenance there, so it sends no alert")
    # A list of values that are all unknown says nothing more than that there is no answer.
    told = lambda rows: [f"{p['untrusted'].get('service') or ''}: {p['untrusted'].get('detail') or ''}".strip(": ") for p in rows if isinstance(p.get("untrusted"), dict)]
    texts, done = ([], []) if silent and not any(p.get("unreachable") for p in open_) else (told(open_), []) if silent else (told(rest), told([p for p in open_ if p.get("acknowledged") and p not in aside]))
    # The one word for a host also counts what runs on it and what was removed. So its own problems decide.
    # The list can be cut. Then nobody can say what else there is, and that word stands.
    state, listed = HEALTH.get(host["state"], "unknown"), bool(open_) and host.get("problems") in (None, len(open_))
    calm = listed and not rest and not silent
    if calm:
        state = "working"
    elif listed and not silent and state in ("warning", "problem"):
        state = "problem" if any(p["state"] == "crit" for p in rest) else "warning"
    return answer(state, since, "No answer" if silent else "Works, its open problems are acknowledged" if calm and done else "", {} if silent else {
        k: round(host[f]) for k, f in (("cpu_percent", "cpu_percent"), ("memory_percent", "ram_percent")) if type(host.get(f)) in (int, float)},
        notes, texts, by, silent, known, done)


def silences(_, wanted, days):
    """When Monitor64 got no answer at all from a machine, for each one that it watches. Only what is over. Other problems are no silence."""
    import httpx
    token = vault.text(key_path()) or os.getenv("NODE64_MCP_TOKEN", "")
    if not token or not ready():
        raise ValueError()

    def read(answer):
        return answer.get("structuredContent") or json.loads(answer["content"][0]["text"])
    with httpx.Client(base_url=origin(), trust_env=False, follow_redirects=False, timeout=15) as client:
        ask = session(client, token)
        listed = read(ask("tools/call", {"name": "monitor64_overview", "arguments": {}}, 2))["hosts"] or []
        over = read(ask("tools/call", {"name": "monitor64_problems", "arguments": {"status": "closed", "range": "24h" if days <= 1 else "7d" if days <= 7 else "30d", "limit": 200}}, 3))["problems"] or []
    hosts = {("hosts", str(h["id"])): h for h in listed}
    rows = [(signals(str(h["name"]), {"address": h.get("address")}), h) for h in hosts.values()]
    said = {}
    for key, want in wanted.items():
        host, _ = pick(want, hosts, rows, ("hosts",))
        if host and not host.get("paused"):
            said[key] = [dict(number=p["id"], starts=p.get("opened"), ends=p.get("closed")) for p in over if p.get("host_id") == host["id"] and p.get("worst") == "unreachable"]
    return said


def overview(token):
    """Every host and every open problem, in one answer. Asked once when several items are opened in a row."""
    import hashlib
    import httpx

    def ask():
        with httpx.Client(base_url=origin(), trust_env=False, follow_redirects=False, timeout=6) as client:
            return session(client, token)("tools/call", {"name": "monitor64_overview", "arguments": {}}, 2)
    result = recent(("node64", origin(), hashlib.sha256(token.encode()).hexdigest()), ask)
    return result.get("structuredContent") or json.loads(result["content"][0]["text"])


# How a storage system calls its folders inside. Nobody has ever given one of them such a name.
INTERNAL = re.compile(r"/share/ZFS[0-9]+_DATA")
GROUP = {"disk": "disk", "raid": "space", "zfs": "space", "store": "space", "fs": "space", "hw": "part"}
SMALL = 10**9


def storage(_, want):
    """The disks of one machine, how full its storage is, and its folders. None if Monitor64 does not watch it."""
    import httpx
    token = vault.text(key_path()) or os.getenv("NODE64_MCP_TOKEN", "")
    if not token or not ready():
        raise ValueError()
    hosts = {("hosts", str(h["id"])): h for h in overview(token)["hosts"] or []}
    host, _ = pick(want, hosts, [(signals(str(h["name"]), {"address": h.get("address")}), h) for h in hosts.values()], ("hosts",))
    if not host or host.get("paused"):
        return None
    with httpx.Client(base_url=origin(), trust_env=False, follow_redirects=False, timeout=6) as client:
        result = session(client, token)("tools/call", {"name": "monitor64_host", "arguments": {"host": str(host["id"])}}, 2)
    data = result.get("structuredContent") or json.loads(result["content"][0]["text"])
    return dict(old=bool(data.get("unreachable")), rows=drives(data.get("services") or [], bool(data.get("unreachable"))))


def drives(services, old=False):
    """The lines about disks and storage. Left out is what helps nobody: a virtual disk without a value of its own,
    empty places where a pool hangs, and tiny file systems that belong to the system."""
    rows, pools = [], {s["key"].partition(":")[2] for s in services if s.get("kind") == "zfs"}
    for s in services:
        group, told = GROUP.get(s.get("kind")), s.get("untrusted") or {}
        if not group or s.get("vanished"):
            continue
        key = s["key"].partition(":")[2]
        now = {m["name"]: m.get("value") for m in s.get("metrics") or []}
        # Without an answer an old warning is no news. The page says already that the machine is silent.
        state = "unknown" if old else {"ok": "working", "warn": "warning", "crit": "problem"}.get(s.get("state"), "unknown")
        bad = state in ("warning", "problem")
        used, free = now.get("used"), now.get("free")
        if s["kind"] == "disk" and not bad and not {"temp", "wear", "realloc", "media_err"} & set(now):
            continue
        if s["kind"] == "fs" and not bad and type(used) in (int, float) and type(free) in (int, float) and used < 100 and free / (1 - used / 100) < SMALL:
            continue
        # Where a pool hangs in the system, with nothing in it. The pool itself has a line.
        if s["kind"] == "fs" and not bad and used == 0 and not key.startswith("/share/"):
            continue
        # The same pool, seen a second time by the virtualization.
        if s["kind"] == "store" and key in pools and not bad:
            continue
        name = str(told.get("name") or key)
        for word in ("Disk ", "Filesystem ", "Storage pool ", "Storage "):
            name = name.removeprefix(word) if name != word.strip() else name
        if s["kind"] == "fs" and key.startswith("/share/"):
            group = "folder"
        # How full it is stands beside it as a number, and a cause often repeats the text.
        cause = str(told.get("cause") or "") if bad else ""
        text = [t for t in str(told.get("text") or "").split(" · ") if not t.endswith("% used") and t not in cause]
        words = [cause, *text, "acknowledged there" if bad and s.get("acknowledged") else ""]
        rows.append(row(group, name, state, " · ".join(str(w) for w in words if w), used, free, now.get("temp"), now.get("trend_days") if used else None,
                        minor=bool(INTERNAL.fullmatch(key))))
    return rows


def shown_only(token, picked, problems):
    """A value can be set to "show only" there. Then it colours the host, and no problem stands in the list. Its reason is asked from the host itself.
    Only for a few hosts at once, because each one is a question of its own."""
    import hashlib
    import httpx
    listed = {p.get("host_id") for p in problems}
    bare = {h["id"]: h for h, _ in picked.values() if h and h.get("state") in ("warn", "crit") and not h.get("paused") and h["id"] not in listed}
    if not bare or len(bare) > ASKED:
        return picked, problems
    found, opened = {}, []

    def one(number):
        # The list, the map and the page of a machine ask for the same host within seconds. One session is enough for all.
        opened or opened.append(session(client, token))
        result = opened[0]("tools/call", {"name": "monitor64_host", "arguments": {"host": str(number)}}, 4)
        return result.get("structuredContent") or json.loads(result["content"][0]["text"])
    try:
        with httpx.Client(base_url=origin(), trust_env=False, follow_redirects=False, timeout=6) as client:
            for number in bare:
                data = recent(("node64-host", origin(), hashlib.sha256(token.encode()).hexdigest(), number), lambda: one(number), 30)
                found[number] = [dict(host_id=number, state=s["state"], service_key=s.get("key"), acknowledged=s.get("acknowledged"), untrusted=dict(
                    service=(s.get("untrusted") or {}).get("name") or s.get("key"), detail=(s.get("untrusted") or {}).get("cause") or (s.get("untrusted") or {}).get("text")))
                    for s in data.get("services") or [] if s.get("state") in ("warn", "crit") and not s.get("vanished")]
    except (httpx.HTTPError, OSError, KeyError, TypeError, ValueError, AttributeError, IndexError):
        pass    # The word for the host is still true without its reason, and the answer says that it is missing.

    def told(h):
        if not h or h["id"] not in bare:
            return h
        if h["id"] not in found:
            return dict(h, unread=True)
        return dict(h, problems=len(found[h["id"]])) if found[h["id"]] else h
    return {k: (told(h), by) for k, (h, by) in picked.items()}, [*problems, *(p for rows in found.values() for p in rows)]


def live(_, wanted):
    """What Monitor64 says about each item, from one overview."""
    import httpx
    import hashlib
    token = vault.text(key_path()) or os.getenv("NODE64_MCP_TOKEN", "")
    if not token or not ready():
        raise ValueError()

    data = overview(token)
    hosts = {("hosts", str(h["id"])): h for h in data["hosts"] or []}
    rows = [(signals(str(h["name"]), {"address": h.get("address")}), h) for h in hosts.values()]
    said, picked = {}, {key: pick(want, hosts, rows, ("hosts",)) for key, want in wanted.items()}
    problems, opened = data.get("problems") or [], {}
    if any(host and not host.get("paused") and nothing_measured(host, [p for p in problems if p.get("host_id") == host.get("id")]) for host, _ in picked.values()):
        # Since when it is silent stands in another list. Without it everything else is still true.
        def listed():
            with httpx.Client(base_url=origin(), trust_env=False, follow_redirects=False, timeout=6) as client:
                return session(client, token)("tools/call", {"name": "monitor64_problems", "arguments": {}}, 3)
        try:
            more = recent(("node64-problems", origin(), hashlib.sha256(token.encode()).hexdigest()), listed)
            more = more.get("structuredContent") or json.loads(more["content"][0]["text"])
            opened = {p["host_id"]: p["opened"] for p in more.get("problems") or [] if p.get("state") == "unreachable" and p.get("host_id") and p.get("opened")}
        except (httpx.HTTPError, OSError, KeyError, TypeError, ValueError, AttributeError, IndexError):
            pass
    picked, problems = shown_only(token, picked, problems)
    for key, (host, by) in picked.items():
        if not host:
            continue
        try:
            said[key] = judged(host, by, problems, opened)
        except (KeyError, TypeError, ValueError, AttributeError):
            # One host that is told in another way must not hide all the others.
            said[key] = answer("unknown", says="Its answer was not understood", by=by)
    return said
