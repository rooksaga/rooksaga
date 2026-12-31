"""Read-only GitHub and Forgejo repository reader. No git checkout or Ansible runtime."""
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
from urllib.parse import quote, urlsplit

from apps.kit import ConnectError, accept, digest, vault
from apps.saved import Told

manifest=json.loads(Path(__file__).with_name("manifest.json").read_text())
LABEL = "Ansible"
MAX_FILE=262144
ID=re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
EXCLUDE=re.compile(r"secret|(^|[._/-])(vault|credentials?|passwords?|private|host_vars|group_vars|vars|defaults|files|templates)([._/-]|$)",re.I)


def key_path():
    binding=["ansible",os.environ["APP_STORE_TENANT"],os.environ["APP_STORE_ADMIN"]]
    return Path(os.getenv("ANSIBLE_PRIVATE_DIR","/var/lib/muninn-private")) / hashlib.sha256(json.dumps(binding).encode()).hexdigest()


def ready():
    return bool(os.getenv("APP_STORE_TENANT") and os.getenv("APP_STORE_ADMIN") and vault.text(key_path()) is not None)


def config():
    if not ready():
        raise ValueError()
    return vault.hide(json.loads(vault.read(key_path())))


def save_key(settings):
    vault.write(key_path(),json.dumps(settings))


def valid_path(s):
    return len(s)<=512 and all(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_ .-]*",part)
                               for part in s.split("/"))


def valid_branch(branch):
    return isinstance(branch,str) and valid_path(branch) and ".." not in branch and " " not in branch


def validate(values):
    provider=values["provider"]
    repo=values["repository"].strip().rstrip("/").removesuffix(".git")
    branch=values.get("branch","").strip()
    folder=values.get("folder","").strip().strip("/")
    token=values.get("token","").strip()
    ca=values.get("ca","").strip()
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/[\w.-]+/[\w.-]+",repo,re.ASCII):
        raise ValueError()
    u=urlsplit(repo)
    if provider not in ("github","forgejo") or u.port==0:
        raise ValueError()
    if (provider=="github")!=(u.netloc.lower()=="github.com") or (provider=="github" and ca):
        raise ValueError()
    if any(part in (".","..") for part in u.path.split("/")):
        raise ValueError()
    if (branch and not valid_branch(branch)) or (folder and not valid_path(folder)):
        raise ValueError()
    if token and not re.fullmatch("[a-zA-Z0-9_.-]{8,512}",token):
        raise ValueError()
    if ca and not re.fullmatch(r"-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----",ca):
        raise ValueError()
    return dict(provider=provider,repository=repo,branch=branch,folder=folder,token=token,ca=ca)


class GitLookupError(Told):
    """Only locally defined messages may reach the connection card."""


@contextmanager
def opened(settings):
    """A function that sends one GET request to this repository."""
    import httpx
    url=urlsplit(settings["repository"])
    github=settings["provider"]=="github"
    origin="https://api.github.com" if github else "https://"+url.netloc+"/api/v1"
    prefix=origin+"/repos"+url.path
    headers={"Accept":"application/json"}
    if settings["token"]:
        headers["Authorization"]=("Bearer " if github else "token ")+settings["token"]
    tls=ssl.create_default_context(cadata=settings["ca"] or None)
    with httpx.Client(verify=tls,trust_env=False,follow_redirects=False,timeout=10) as client:
        def get(suffix,step,limit=1_000_000):
            with client.stream("GET",prefix+suffix,headers=headers) as response:
                provider = "GitHub" if github else "Forgejo"
                status = response.status_code
                location = response.headers.get("location","").lower()
                auth_redirect = response.is_redirect and any(word in location for word in
                    ("authentik","/auth/","/login","/authorize","/oauth","/sso/"))
                if auth_redirect or (status==200 and "text/html" in response.headers.get("content-type","").lower()):
                    raise GitLookupError(
                        f"{provider} API returned a browser redirect or HTML during {step} lookup. "
                        "A sign-in gateway such as Authentik may be in front of the API. "
                        "Rooksaga cannot use your browser session. Check the API address and machine access.")
                if status in (401,403,404) and step in ("repository","branch"):
                    access = "Contents read" if github else "read:repository"
                    hint = ("Check that the token can read this repository" if settings["token"]
                            else "For a private repository, enter a read-only token")
                    suffix = " Clear Branch to use the default." if step=="branch" else ""
                    raise GitLookupError(
                        f"{provider} returned HTTP {status} during {step} lookup. "
                        f"{hint} ({access}). Browser sign-in does not grant API access. "
                        "Check the owner and repository name."+suffix)
                if status == 404:
                    advice = {
                        "file list": "The branch was found. Check access to Git trees and retry the listing.",
                        "file": "The file list was found. Refresh it before choosing the file again."
                    }
                    raise GitLookupError(f"{provider} returned HTTP 404 during {step} lookup. {advice[step]}")
                response.raise_for_status()
                raw=bytearray()
                for part in response.iter_bytes():
                    raw.extend(part)
                    if len(raw)>limit:
                        raise ValueError()
            return json.loads(raw)
        yield get


def listing(get,settings,expected=None,wanted=None):
    """The commit that is read and its eligible files, path to blob. Variable files only if `wanted` names them."""
    github=settings["provider"]=="github"
    if not settings["branch"]:
        default=get("","repository")["default_branch"]
        if not valid_branch(default):
            raise ValueError()
        # Save the verified branch alongside the repository after a successful check.
        settings["branch"]=default
    branch=get("/branches/"+quote(settings["branch"],safe=""),"branch")
    commit=branch["commit"]["sha" if github else "id"]
    if not ID.fullmatch(commit):
        raise ValueError()
    if expected is not None and commit!=expected:
        raise Changed()
    tree=get("/git/trees/"+commit+"?recursive=1","file list",8_000_000)
    if tree.get("truncated"):
        raise TooLarge()
    files={}
    for row in tree["tree"]:
        name=row["path"]
        if (row["type"]!="blob" or str(row.get("mode")) not in ("100644","100755") or
                not valid_path(name) or (EXCLUDE.search(name) and not (wanted and wanted(name))) or not ID.fullmatch(row["sha"])):
            continue
        if settings["folder"] and not name.startswith(settings["folder"]+"/"):
            continue
        if not name.lower().endswith((".yaml",".yml",".ini")) and name.split("/")[-1] not in ("hosts","inventory"):
            continue
        if int(row.get("size") or 0)<=MAX_FILE:
            files[name]=row["sha"]
    return commit,files


def content(get,files,path):
    """Text of one file, or ValueError. Encrypted values stop here."""
    obj=get("/git/blobs/"+files[path],"file")
    if obj["encoding"]!="base64" or obj.get("sha")!=files[path]:
        raise ValueError()
    data=base64.b64decode("".join(obj["content"].split()),validate=True)
    if len(data)>MAX_FILE or b"\0" in data or b"$ANSIBLE_VAULT" in data:
        raise ValueError()
    return data.decode("utf-8-sig")


def inspect_repository(settings,path=None,expected=None):
    with opened(settings) as get:
        commit,files=listing(get,settings,expected if path is not None else None)
        if path is None:
            return dict(commit=commit,files=sorted(files))
        if path not in files:
            raise ValueError()
        return dict(commit=commit,blob=files[path],path=path,summary=summarize(path,content(get,files,path)))


class Changed(Exception):
    pass


class TooLarge(ValueError):
    pass


def summarize(path,text):
    """Only fixed labels and counts may leave this parser. Never render variables or invoke plugins."""
    if not path.lower().endswith((".yaml",".yml")):
        groups=hosts=0
        section="hosts"
        for line in text.splitlines():
            line=line.strip()
            if not line or line.startswith(("#",";")):
                continue
            if line.startswith("["):
                section=line.strip("[]").split(":")[-1]
                groups+=int(section not in ("vars","children"))
            elif section not in ("vars","children") and "=" not in line.split()[0]:
                hosts+=1
        return {"Inventory sections":groups,"Host entries":hosts}
    doc=parsed(text)
    if isinstance(doc,dict):
        groups=hosts=0
        def walk(group):
            nonlocal groups,hosts
            if not isinstance(group,dict):
                return
            groups+=1
            if isinstance(group.get("hosts"),dict):
                hosts+=len(group["hosts"])
            if isinstance(group.get("children"),dict):
                for child in group["children"].values():
                    walk(child)
        for group in doc.values():
            walk(group)
        if "plugin" in doc:
            return {"Dynamic inventory definitions":1}
        if "dependencies" in doc:
            return {"Role dependencies":len(doc["dependencies"]) if isinstance(doc["dependencies"],list) else 0}
        if any(isinstance(g,dict) and ("hosts" in g or "children" in g) for g in doc.values()):
            return {"Inventory groups":groups,"Host entries":hosts}
        return {"YAML mapping entries":len(doc)}
    if not isinstance(doc,list):
        raise ValueError()
    result={"Plays":0,"Role references":0,"Tasks":0,"Handlers":0,"Imports and includes":0}
    def count(rows,kind="Tasks"):
        if not isinstance(rows,list):
            return
        for row in rows:
            if not isinstance(row,dict):
                continue
            if "hosts" in row:
                result["Plays"]+=1
                if isinstance(row.get("roles"),list):
                    result["Role references"]+=len(row["roles"])
                for key in ("pre_tasks","tasks","post_tasks","handlers"):
                    count(row.get(key),"Handlers" if key=="handlers" else "Tasks")
            else:
                result[kind]+=1
                for key in ("block","rescue","always"):
                    count(row.get(key),kind)
            if any(k.split(".")[-1] in ("include_tasks","import_tasks","include_role","import_role","import_playbook")
                   for k in row if isinstance(k,str)):
                result["Imports and includes"]+=1
    count(doc)
    return result


def parsed(text,anchors=False):
    """Plain YAML only: no tags and no deep nesting. Anchors only for a reader that never walks deeper by itself."""
    import yaml
    try:
        depth = 0
        for i,event in enumerate(yaml.parse(text,Loader=yaml.BaseLoader)):
            if isinstance(event,yaml.events.CollectionStartEvent):
                depth += 1
                if depth > 50:
                    raise ValueError()
            elif isinstance(event,yaml.events.CollectionEndEvent):
                depth -= 1
            if i>=30000 or (isinstance(event,yaml.events.AliasEvent) and not anchors) or getattr(event,"tag",None):
                raise ValueError()
        doc=yaml.load(text,Loader=yaml.BaseLoader)
    except (yaml.YAMLError,RecursionError):
        raise ValueError() from None
    return doc


def test_connection(settings):
    result=inspect_repository(config())
    return f"Repository readable. {len(result['files'])} eligible files."


def card():
    """What an administrator sees of the connection. The token and the certificate never leave."""
    cfg=config()
    return {k:cfg[k] for k in ("provider","repository","branch","folder")}


def connect(values):
    """Reads the repository once with what was sent. Only then is it saved, with the branch that was found."""
    import httpx
    try:
        settings=validate(values)
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
        raise ConnectError(422,"Check HTTPS repository URL, provider, branch, folder and token.") from None
    unreadable="Check access, TLS and file selection. Encrypted, oversized and unsupported YAML files are skipped."
    try:
        inspect_repository(settings)
    except GitLookupError as exc:
        raise ConnectError(502,str(exc)) from None
    except TooLarge:
        raise ConnectError(422,"Repository tree was truncated. Partial results omitted.") from None
    except httpx.HTTPStatusError as exc:
        raise ConnectError(502,f"Git host returned HTTP {exc.response.status_code}. Check repository, branch and read permissions.") from None
    except (httpx.HTTPError,OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError,AttributeError):
        raise ConnectError(422,unreadable) from None
    def keep():
        try:
            save_key(settings)
        except (OSError,ValueError):
            raise ConnectError(422,unreadable) from None
    return "Connected read-only. Its hosts are now under Inventory, Discovery.",True,keep


# What discovery reads: names of hosts and groups, the address of a host, and the names of roles.
# No other variable leaves this file, and variable folders are never requested.
RULES=manifest["discovery"]
HOST=re.compile(r"[A-Za-z0-9_](?:[A-Za-z0-9_.-]{0,250}[A-Za-z0-9_])?")
MOST_INVENTORIES,MOST_PLAYBOOKS=40,150
ELSEWHERE={"roles","tasks","handlers","meta","molecule","tests","test","collections","library","plugins"}


def is_inventory(path):
    *folders,name=path.lower().split("/")
    return not ELSEWHERE & set(folders) and (name.split(".")[0] in ("hosts","inventory") or bool({"inventory","inventories"} & set(folders)))


def is_playbook(path):
    return path.lower().endswith((".yml",".yaml")) and not is_inventory(path) and not ELSEWHERE & set(path.lower().split("/")[:-1])


def address(value):
    """A host name or an IP address. A template or anything else counts as unknown."""
    from ipaddress import ip_address
    if not isinstance(value,str):
        return ""
    try:
        return str(ip_address(value.strip()))
    except ValueError:
        return value.strip() if HOST.fullmatch(value.strip()) else ""


def read_inventory(path,text):
    """Hosts with address and groups. The second value counts entries that are no plain names."""
    hosts,parents,odd={},{},0
    def add(group,name,values):
        nonlocal odd
        if not HOST.fullmatch(name):
            odd+=1
            return
        row=hosts.setdefault(name,dict(address="",groups=set()))
        row["address"]=address(values.get("ansible_host")) or row["address"]
        row["groups"].add(group)
    if path.lower().endswith((".yml",".yaml")):
        doc=parsed(text)
        if not isinstance(doc,dict) or "plugin" in doc:
            return {},0
        def walk(name,group,above):
            if not isinstance(group,dict):
                return
            if above:
                parents.setdefault(name,set()).add(above)
            for host,values in (group.get("hosts") if isinstance(group.get("hosts"),dict) else {}).items():
                add(name,str(host),values if isinstance(values,dict) else {})
            for child,body in (group.get("children") if isinstance(group.get("children"),dict) else {}).items():
                parents.setdefault(child,set()).add(name)
                walk(child,body,name)
        for name,group in doc.items():
            walk(name,group,"")
    else:
        group,kind="ungrouped","hosts"
        for line in text.splitlines():
            line=line.strip()
            if not line or line[0] in "#;":
                continue
            if line.startswith("["):
                group,_,kind=line.strip("[]").partition(":")
                kind=kind or "hosts"
            elif kind=="children":
                parents.setdefault(line.split()[0],set()).add(group)
            elif kind=="hosts":
                name,*pairs=line.split()
                add(group,name,dict(p.split("=",1) for p in pairs if "=" in p))
    for row in hosts.values():
        queue=list(row["groups"])
        while queue:
            for above in parents.get(queue.pop(),()):
                if above not in row["groups"]:
                    row["groups"].add(above)
                    queue.append(above)
    return hosts,odd


def read_plays(text):
    """Pairs of host pattern and role names."""
    doc=parsed(text,anchors=True)
    result=[]
    for play in doc if isinstance(doc,list) else []:
        if not isinstance(play,dict) or "hosts" not in play:
            continue
        roles=[]
        for r in play.get("roles") if isinstance(play.get("roles"),list) else []:
            roles.append(r.get("role") or r.get("name") if isinstance(r,dict) else r)
        for part in ("pre_tasks","tasks","post_tasks"):
            for task in play.get(part) if isinstance(play.get(part),list) else []:
                for key,value in task.items() if isinstance(task,dict) else ():
                    if str(key).split(".")[-1] in ("import_role","include_role") and isinstance(value,dict):
                        roles.append(value.get("name"))
        pattern=play["hosts"]
        result.append((":".join(map(str,pattern)) if isinstance(pattern,list) else str(pattern),
                       [r for r in roles if isinstance(r,str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",r)]))
    return result


def matches(pattern,name,groups):
    from fnmatch import fnmatchcase
    known={name,"all"}|groups
    chosen=False
    for part in re.split(r"[:,]",pattern):
        part=part.strip()
        hit=any(fnmatchcase(k,part.lstrip("!&")) for k in known)
        if part.startswith("!"):
            if hit:
                return False
        elif part.startswith("&"):
            if not hit:
                return False
        elif part:
            chosen|=hit
    return chosen


def short(names):
    """All names, or as many as fit, and how many are left out."""
    names=sorted(names)
    for n in range(len(names),0,-1):
        text=", ".join(names[:n])+(f" and {len(names)-n} more" if n<len(names) else "")
        if len(text)<=500:
            return text
    return ""


def discover(settings):
    """Hosts of every inventory, with the roles that playbooks give them. Nothing is executed."""
    rows,odd,broken,unread=[],0,[],0
    with opened(settings) as get:
        _,files=listing(get,settings)
        inventories=[p for p in sorted(files) if is_inventory(p)]
        playbooks=[p for p in sorted(files) if is_playbook(p)]
        if len(inventories)>MOST_INVENTORIES or len(playbooks)>MOST_PLAYBOOKS:
            raise GitLookupError("Too many files to read at once. Choose the Ansible folder in the App Store.")
        found={}
        for path in inventories:
            try:
                hosts,strange=read_inventory(path,content(get,files,path))
            except GitLookupError:
                raise
            except ValueError:
                broken.append(path)
                continue
            odd+=strange
            here=found.setdefault(path.rpartition("/")[0],{})
            for name,row in hosts.items():
                old=here.setdefault(name,dict(address="",groups=set()))
                old["address"]=row["address"] or old["address"]
                old["groups"]|=row["groups"]
        plays=[]
        for path in playbooks:
            try:
                plays+=read_plays(content(get,files,path))
            except GitLookupError:
                raise
            except ValueError:
                unread+=1
    for folder,hosts in sorted(found.items()):
        for name,row in sorted(hosts.items()):
            roles={r for pattern,names in plays if matches(pattern,name,row["groups"]) for r in names}
            key=folder+":"+name
            rows.append(dict(ref=digest(["Ansible",settings["repository"],"ansible_hosts",key]),provider="Ansible",
                instance=settings["repository"],source="ansible_hosts",external=key,name=name,
                fields=accept(RULES["ansible_hosts"]["attributes"],dict(hostname=name,address=row["address"],
                    automation_groups=short(row["groups"]-{"all","ungrouped"}),automation_roles=short(roles)))))
    # A file that cannot be read may hide hosts, so nothing counts as missing then.
    status={"ansible_hosts":f"{len(rows)}, but {len(broken)} inventory files could not be read" if broken else str(len(rows)),
            "Playbooks read":str(len(playbooks)-unread)}
    if odd:
        status["Entries that are no plain names, such as ranges"]=str(odd)
    if unread:
        status["Playbooks that could not be read"]=str(unread)
    return rows,status


# The reader of roles belongs to this app. It needs the functions above, so it comes last.
from . import roles  # noqa: E402,F401
