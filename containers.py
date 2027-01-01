"""Applications that run in containers. A log collector names the machine and the container, and only these names are read.

Containers with a similar name belong to one application, such as its web part, its database and its cache. That is a
guess by name, so it only suggests, and a person can take a group apart. A quiet container is not a stopped one."""
from datetime import datetime, timedelta, timezone
import logging
import os
import re

import httpx
from psycopg.types.json import Jsonb

from core.appstate import current, having
from core.live import SURE, about, machine, pick

log = logging.getLogger("rooksaga.containers")
FRESH, AGAIN = timedelta(hours=23), timedelta(hours=3)
# The first look goes back a week, day by day. What was not heard for a month is not suggested any more.
FIRST, SHOWN, QUIET = 7, timedelta(days=30), timedelta(hours=36)
# Nobody is asked about something that was only tried out, or that is gone: it has to be heard on so many days, and once in the last week.
DAYS, GONE = 3, timedelta(days=7)
# The app that asks applications for their version also knows how their names are written.
SOURCE = next(iter(having("versions.read").values()))
VERSION = re.compile(r"[vV]?[0-9][0-9A-Za-z.~+-]{0,40}")
NUMBER = re.compile(r"[-_][0-9]+$")
# A second word that names a part of an application, not another application.
PARTS = frozenset("app web server api frontend backend worker cron scheduler proxy gateway init start setup migrate db database postgres postgresql mysql mariadb mongo mongodb redis valkey memcached cache queue search storage backup exporter sidecar agent vpn".split())


# What an image is built on says nothing about the application in it.
BASES = frozenset("alpine arch base baseimage busybox debian distroless fedora linux rocky ubi ubuntu wolfi".split())
# Words that only say that it is an image, as in "Photos server image".
PLAIN = frozenset("container image images official".split())


def sources():
    """Apps that can name containers. Each says so in its manifest."""
    return having("containers.read")


def wanted(db, tenant, key):
    now = current(db,tenant,key)
    return bool(now["enabled"] and now["settings"].get("containers"))


def words(name):
    return [w for w in re.split(r"[^a-z0-9]+",NUMBER.sub("",name.casefold())) if w]


def grouped(names, apart=()):
    """Word to its containers. The first word is the application if several share it or the rest names a part."""
    first, result = {}, {}
    for n in names:
        first.setdefault((words(n) or [n.casefold()])[0],[]).append(n)
    for word,rows in first.items():
        for n in rows:
            alone = len(rows) == 1 and not NUMBER.search(n) and not set(words(n)[1:]) & PARTS
            result.setdefault(NUMBER.sub("",n.casefold()) if alone or word in apart else word,[]).append(n)
    return {w:sorted(r) for w,r in result.items()}


def built_as(image):
    """The application that an image is made for, by the first word of its name. Empty for a helper or a bare system."""
    from starter import HELPERS
    own = [w for w in words(image.split("/")[-1].split(":")[0]) if w not in PLAIN]
    return own[0] if own and not own[0].isdigit() and not set(own) & BASES and own[0] not in PARTS | HELPERS else ""


def by_image(groups, images, apart=()):
    """An image names its application better than the name that somebody gave the container. Word to its containers, the
    words before, and the versions that the images say."""
    result = {}
    for word,rows in groups.items():
        said = {n:w for n in rows if (w := built_as(images.get(n,("",""))[0]))}
        # A helper beside it may come from somewhere else. What agrees with the name of the containers counts then,
        # and after that what the containers say that have no second word, such as "booth-01" beside "booth-01-tunnel".
        first = {(words(word) or [word])[0]} & set(said.values())
        plain = {w for n,w in said.items() if len(words(n)) == 1}
        only = set(said.values()) if len(set(said.values())) == 1 else first or (plain if len(plain) == 1 else set())
        row = result.setdefault(word if not only or first or only & set(apart) or word in apart else next(iter(only)),dict(rows=[],own=[],also=[],versions=set()))
        row["own"] += [n for n in said if said[n] in only]
        row["rows"] += rows
        row["also"].append(word)
        row["versions"] |= {images[n][1] for n in said if said[n] in only and VERSION.fullmatch(images[n][1])}
    return {w:dict(rows=sorted(r["rows"]),own=sorted(r["own"]),also=r["also"],versions=sorted(r["versions"])) for w,r in result.items()}


def spelled(word):
    """How people write it. An unknown name stays as it is, only with a capital letter if it is one plain word."""
    from starter import SPELLED
    short = re.sub(r"[^a-z0-9]","",word)
    proper = {re.sub(r"[^a-z0-9]","",k.casefold()):k for k in SOURCE.KNOWN}
    return SPELLED.get(short) or proper.get(short) or (word.capitalize() if word.isalpha() else word)


def heard(db, tenant):
    """(machine name, container) to the last time it wrote something, what its image said then, and on which days it was heard. From the database."""
    on, last, days = [k for k in sources() if wanted(db,tenant,k)], {}, {}
    if on:
        for r in db.execute("SELECT heard,heard_at FROM container_reading WHERE tenant=%s AND source=ANY(%s) AND problem='' AND heard_at>now()-%s",(tenant,on,SHOWN)).fetchall():
            for host,names in r["heard"].items():
                for n in names:
                    days.setdefault((host,n),set()).add(r["heard_at"].date())
                    if (host,n) not in last or last[host,n][0] < r["heard_at"]:
                        last[host,n] = (r["heard_at"],*(names[n] if isinstance(names,dict) else ("","")))
    return last, on, days


def split(db, tenant):
    rows = db.execute("SELECT DISTINCT ON (machine,word) machine,word,apart FROM container_split WHERE tenant=%s ORDER BY machine,word,id DESC",(tenant,)).fetchall()
    return {(r["machine"],r["word"]) for r in rows if r["apart"]}


def machines(state, names, provider):
    """Name of a machine to its CI. A name that fits several CIs, or none, stays out."""
    from core.reconcile import signals
    wants, found = {k:dict(about(state,provider,"",k),records=[]) for k in state["item"] if machine(state,k)}, {}
    # Each name by itself: a machine that was renamed reports under both for a while. What it is called now comes before an earlier name.
    for n in names:
        own, by = [(signals(n,{}),n)], {}
        for key,want in wants.items():
            hit, sign = pick(want,{},own)
            if hit:
                by.setdefault(sign,[]).append(key)
        for sign in SURE:
            if sign in by:
                if len(by[sign]) == 1:
                    found[n] = by[sign][0]
                break
    return found


def running(db, tenant, state):
    """(machine, software) to its containers, and the names of machines without a CI."""
    last, on, days = heard(db,tenant)
    if not last:
        return {}, []
    hosts = {}
    for (host,name),said in last.items():
        hosts.setdefault(host,{})[name] = said
    known, apart, found = machines(state,sorted(hosts),on[0]), split(db,tenant), {}
    now, title = datetime.now(timezone.utc), sources()[on[0]].manifest["name"]
    for host,names in sorted(hosts.items()):
        if not (item := known.get(host)):
            continue
        mine = {w for m,w in apart if m == item}
        for word,group in by_image(grouped(names,mine),{n:said[1:] for n,said in names.items()},mine).items():
            rows, at = group["rows"], max(names[n][0] for n in group["rows"])
            # Under its earlier name the same machine said this before.
            if (before := found.get((item,spelled(word)))) and before["heard"] > at:
                continue
            # Every name that the machine had counts, so that a new name does not make its programs new.
            known_for = len(set().union(*(days.get((h,n),()) for h,k in known.items() if k == item for n in rows)))
            found[item,spelled(word)] = dict(names=[],brief=known_for < DAYS or now-at > GONE,versions=group["versions"],also=[spelled(w) for w in group["also"]],source=title,read_at=at,containers=rows,own={n:names[n][2].lstrip("vV") if VERSION.fullmatch(names[n][2]) else "" for n in group["own"]},heard=at,quiet=now-at > QUIET,
                                             word=word,apart=next((w for w in mine if w in (words(rows[0])[:1] or [""])+[built_as(names[rows[0]][1])]),""))
    return found, sorted(set(hosts)-set(known))


def refresh(connect, tenant, key, app, force=False):
    """Once a day. The first look goes back a week, so that a quiet container is known as well."""
    with connect() as db:
        if not wanted(db,tenant,key) or not app.ready():
            return 0
        last = db.execute("SELECT problem,recorded_at,(SELECT max(heard_at) FROM container_reading WHERE tenant=%(t)s AND source=%(s)s AND problem='') AS good FROM container_reading WHERE tenant=%(t)s AND source=%(s)s ORDER BY id DESC LIMIT 1",dict(t=tenant,s=key)).fetchone()
        now = db.execute("SELECT now() AS at").fetchone()["at"]
    if last and not force and now-last["recorded_at"] < (AGAIN if last["problem"] else FRESH):
        return 0
    days = min(FIRST,max(1,(now-last["good"]).days+1)) if last and last["good"] else FIRST
    rows, problem = [], ""
    try:
        for n in reversed(range(days)):
            end = now-timedelta(days=n)
            rows.append((app.containers(app.config(),end-timedelta(days=1),end),end))
    except (httpx.HTTPError,OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError) as exc:
        log.warning("Containers not read: %s",type(exc).__name__)
        rows, problem = [({},now)], "It did not answer."
    with connect() as db:
        for found,end in rows:
            db.execute("INSERT INTO container_reading(tenant,source,heard,heard_at,problem) VALUES (%s,%s,%s,%s,%s)",(tenant,key,Jsonb(found),end,problem))
    return len(rows)


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    return sum(refresh(connect,tenant,k,a) for k,a in sources().items()) if tenant else 0


def trouble(db, tenant):
    """Whether the last look failed, and when the last good one was."""
    for key in sources():
        if wanted(db,tenant,key):
            last = db.execute("SELECT problem FROM container_reading WHERE tenant=%s AND source=%s ORDER BY id DESC LIMIT 1",(tenant,key)).fetchone()
            return "waiting" if not last else "failed" if last["problem"] else ""
    return "off"
