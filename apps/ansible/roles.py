"""What one role installs. Reads its task files, and its variables only to find plain lists of names.

The name of such a list is free, so a person confirms once which list holds the components.
No value of a variable leaves this file, except the entries of a list somebody asked for and a plain version."""
import re

from . import content, listing, opened, parsed

ROLE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,79}")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,99}")
ENTRY = re.compile(r"[A-Za-z0-9@][A-Za-z0-9_.@/:+ -]{0,59}")
SECRET = re.compile(r"secret|passw|passphrase|token|credential|api_?key|private|vault|pin\b|salt",re.I)
LOOPS = ("loop","with_items","with_list","with_flattened")
MOST = 200
# A plain version, such as 3.4.2, v3.4 or 3.4.2-slim. Anything that is put together during a run does not look like this.
VERSION = re.compile(r"[vV]?[0-9]{1,8}(\.[0-9]{1,8}){0,3}([-+][A-Za-z0-9.]{1,24})?")
# What an entry says about itself, next to its name. An entry without such a word is installed and on.
STATES = {**dict.fromkeys(("absent","removed","uninstalled"),"leaving"),**dict.fromkeys(("disabled","stopped","off","no","false"),"off"),
          **dict.fromkeys(("present","installed","enabled","started","latest","on","yes","true"),"")}


class Unreadable(ValueError):
    """Only texts written here."""


def folder(role, path):
    """Rest of the path inside this role, or None."""
    parts = path.split("/")
    for i in range(len(parts)-2):
        if parts[i] == "roles" and parts[i+1] == role:
            return "/".join(parts[i+2:])


def variables(rest):
    return rest is not None and re.fullmatch(r"(defaults|vars)/main\.ya?ml",rest)


def names(settings):
    """Roles that have variables to look at."""
    found = set()
    def wanted(path):
        parts = path.split("/")
        for i in range(len(parts)-2):
            if parts[i] == "roles" and ROLE.fullmatch(parts[i+1]) and variables("/".join(parts[i+2:])):
                found.add(parts[i+1])
        return False
    with opened(settings) as get:
        listing(get,settings,wanted=wanted)
    return sorted(found)


def versions(settings, wanted):
    """Role to its variables that end in "version" and hold a plain one. Only from the defaults, and no other value is looked at."""
    wanted, found = {r for r in wanted if ROLE.fullmatch(r)}, {}
    default = lambda role,path: re.fullmatch(r"defaults/main\.ya?ml",folder(role,path) or "")
    with opened(settings) as get:
        _, files = listing(get,settings,wanted=lambda path: any(default(r,path) for r in wanted))
        for role in sorted(wanted):
            paths = [p for p in files if default(role,p)]
            # The same name in two places: nobody can say which one is used.
            if len(paths) != 1:
                continue
            try:
                doc = parsed(content(get,files,paths[0]),anchors=True)
            except ValueError:
                continue
            found[role] = {n:v for n,v in (doc.items() if isinstance(doc,dict) else ()) if isinstance(n,str) and NAME.fullmatch(n) and
                           n.split("_")[-1] == "version" and not SECRET.search(n) and isinstance(v,str) and VERSION.fullmatch(v)}
    return found


def state(block):
    """"" if the part is meant to be there and on, otherwise off, leaving, or unclear when it is only decided during a run."""
    said = [STATES.get(str(block[k]).casefold(),"unclear") for k in ("state","enabled") if k in block]
    return next((s for s in ("leaving","off","unclear") if s in said),"")


def plain(value):
    """Entries of a list, if all of them are plain names. A list of blocks counts when each block has a name.
    An entry that is not simply there and on comes with its state."""
    if not isinstance(value,list) or not 0 < len(value) <= MOST:
        return None
    rows = [v.get("name") if isinstance(v,dict) else v for v in value]
    if not all(isinstance(v,str) and ENTRY.fullmatch(v) for v in rows):
        return None
    # A long run of letters and digits is more likely a key than a name.
    if any(re.search(r"[A-Za-z0-9]{25,}",v) for v in rows):
        return None
    states = {}
    for v,name in zip(value,rows):
        states.setdefault(name,state(v) if isinstance(v,dict) else "")
    return [dict(name=n,state=s) if s else n for n,s in states.items()]


def read(settings, role):
    """All plain lists of this role, and its tasks reduced to title, module and the list they go through."""
    if not ROLE.fullmatch(role):
        raise Unreadable("Unknown role.")
    lists, tasks = {}, []
    with opened(settings) as get:
        commit, files = listing(get,settings,wanted=lambda path: variables(folder(role,path)))
        mine = {folder(role,path):path for path in files if folder(role,path) is not None}
        sources = [p for rest,p in sorted(mine.items()) if variables(rest)]
        if not sources:
            raise Unreadable("This role has no variables to look at, or it is gone.")
        for path in sources:
            try:
                doc = parsed(content(get,files,path),anchors=True)
            except ValueError:
                raise Unreadable("The variables of this role hold encrypted values or special entries, so they are not read.") from None
            for name,value in doc.items() if isinstance(doc,dict) else ():
                rows = plain(value) if NAME.fullmatch(str(name)) and not SECRET.search(name) else None
                if rows:
                    lists[name] = rows
        for rest,path in sorted(mine.items()):
            if re.fullmatch(r"tasks/[A-Za-z0-9_-]+\.ya?ml",rest):
                try:
                    tasks += steps(parsed(content(get,files,path),anchors=True),set(lists))
                except ValueError:
                    continue
    return commit, lists, tasks


def steps(rows, lists, depth=0):
    result = []
    for task in rows if isinstance(rows,list) and depth < 5 else ():
        if not isinstance(task,dict):
            continue
        for part in ("block","rescue","always"):
            result += steps(task.get(part),lists,depth+1)
        loop = " ".join(str(task[k]) for k in LOOPS if isinstance(task.get(k),str))
        through = sorted(n for n in lists if re.search(rf"\b{n}\b",loop))
        title = task.get("name") if isinstance(task.get("name"),str) else ""
        # A title is free text. It is left out if it could hold a value or a secret.
        if "{{" in title or SECRET.search(title) or re.search(r"[A-Za-z0-9]{25,}",title):
            title = ""
        module = next((k for k in task if isinstance(k,str) and ("." in k or k in ("apt","package","pip","command","shell","copy","template","file","service"))),"")
        if title or through:
            result.append(dict(title=" ".join(title.split())[:100],module=module[:60],lists=through))
    return result[:300]
