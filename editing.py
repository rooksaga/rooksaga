"""What an editor may do like an administrator: keep the records. Every address is named here or in the manifest of its feature, one by one.

Whatever is not in this list stays with administrators, also an address that is added later. Within an address,
rights.full() still tells an administrator from an editor, where prices, serial numbers or settings are at stake."""
from dataclasses import replace

import extensions

ROLE = "editor"
ROUTES = {
    "GET": {
        # Records, and what waits for a decision about them.
        "/inventory", "/inventory/advice", "/inventory/applications", "/inventory/connections", "/inventory/doubles", "/inventory/installed",
        "/inventory/missing/{ref}", "/inventory/names", "/inventory/names/loose", "/inventory/parts", "/inventory/redundancy/{ref}", "/inventory/successors", "/inventory/where",
        "/starter", "/planned", "/restart/{ref}", "/backups", "/backups/item/{ref}", "/backups/keeps", "/backups/left", "/backups/promises/{ref}", "/overview", "/tasks", "/proposals", "/waiting/{key}",
        # Articles, drafts and earlier versions included.
        "/knowledge", "/knowledge/articles", "/knowledge/articles/{article}", "/knowledge/articles/{article}/history", "/knowledge/images/{image}",
        "/knowledge/libraries", "/knowledge/told", "/questions", "/questions/item/{ref}",
    },
    "POST": {
        "/inventory", "/inventory/advice", "/inventory/advice/before", "/inventory/connections", "/inventory/where", "/inventory/service/{ref}",
        "/inventory/applications", "/inventory/applications/typical", "/inventory/applications/several", "/inventory/applications/split", "/inventory/applications/leave",
        "/inventory/doubles/join", "/inventory/doubles/apart", "/inventory/installed", "/inventory/installed/roles", "/inventory/names/right", "/inventory/names/refresh",
        "/inventory/parts", "/inventory/parts/leave", "/inventory/redundancy", "/inventory/redundancy/{record}/end", "/inventory/successors", "/starter", "/purpose/{ref}", "/purpose/{ref}/accept", "/purpose/{ref}/unknown",
        "/planned", "/planned/look", "/planned/{record}/stop",
        "/tasks", "/tasks/answer", "/tasks/undo", "/tasks/still-correct", "/proposals/{proposal}", "/waiting/{key}",
        "/knowledge/articles", "/knowledge/articles/{article}/library", "/knowledge/preview", "/knowledge/analysis", "/knowledge/proposal",
        "/knowledge/links/named", "/knowledge/links/ask", "/knowledge/told",
        "/questions", "/interview/{question}", "/interview/{question}/follow", "/interview/{question}/think",
    },
}
for method,path in extensions.editors():
    ROUTES[method].add(path)
# The kinds of records an editor changes at /inventory. Classes and links to sources stay with administrators.
RECORDS = ("item","place","relation")


def on(user, method, path):
    """The same person, with the rights of an editor for this one address, if it is in the list."""
    listed = path in ROUTES.get("GET" if method == "HEAD" else method,())
    return replace(user,edits=True) if user.role == ROLE and listed else user


def assisted(user):
    """The person behind an assistant. Which tools it gets for an editor is decided in mcp_server.may()."""
    return replace(user,edits=True) if user.role == ROLE else user


def priced(change):
    """Whether a suggestion contains an asset or a contract. Only administrators see and decide these."""
    return bool(change.get("asset") or change.get("contract") or change.get("what") in ("asset","contract"))
