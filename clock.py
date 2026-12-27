"""Which day it is. Moments are kept in UTC, but a day begins for each person at their own midnight.

The page sends the zone it shows times in. The connection to the database then uses it, so CURRENT_DATE is the day of the person
who asks, and no query has to think of it. What nobody asks for, such as the checks at night, uses the zone of the installation,
the usual variable TZ. Every moment still arrives in UTC, so nothing else depends on who asks."""
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

import psycopg
from psycopg.adapt import Loader
from psycopg.rows import dict_row
from psycopg.types.json import set_json_loads

HEADER = b"x-rooksaga-zone"
_zone = ContextVar("zone",default=None)


@lru_cache(maxsize=1)
def names():
    return available_timezones()


def known(name):
    return ZoneInfo(name) if name and name in names() else None


def zone():
    """Of the person who asks, else of the installation."""
    return _zone.get() or known(os.getenv("TZ","")) or timezone.utc


def use(name):
    """From here on, for this request only. A name that does not exist is as if none was sent."""
    return _zone.set(known(name) or _zone.get())


def day_of(moment):
    return moment.astimezone(zone()).date()


def today():
    return day_of(datetime.now(timezone.utc))


def offset(now=None):
    """The zone for the database, as the difference to UTC that counts now. So a name that only one of the two knows cannot break anything."""
    seconds = int((now or datetime.now(timezone.utc)).astimezone(zone()).utcoffset().total_seconds())
    size = f"{abs(seconds)//3600:02}:{abs(seconds)%3600//60:02}"
    # There the sign stands for the way back to UTC.
    return f"<own>{'-' if seconds > 0 else '+'}{size}"


class Moment(Loader):
    def load(self, data):
        return datetime.fromisoformat(bytes(data).decode()).astimezone(timezone.utc)


def secret(name):
    """A password from its file. In the environment every program in the container could read it. The old way still works."""
    path = os.getenv(name+"_FILE")
    return Path(path).read_text().strip() if path else os.getenv(name)


@lru_cache(maxsize=1)
def renames():
    """Classes that had another name before. The model keeps the earlier name, so no table has to be rewritten."""
    rows = json.loads(Path(__file__).with_name("model").joinpath("catalog.json").read_text(encoding="utf-8"))["classes"].values()
    return [(json.dumps(old).encode(),json.dumps(row["label"]).encode()) for row in rows for old in row.get("earlier",())]


def read_json(data):
    """What was stored under an earlier name of a class arrives under the one of today, in every table alike."""
    data = data.encode() if isinstance(data,str) else bytes(data)
    for old,new in renames():
        data = data.replace(old,new)
    return json.loads(data)


def connect():
    db = psycopg.connect(password=secret("PGPASSWORD"),row_factory=dict_row,connect_timeout=4,options="-c TimeZone="+offset())
    db.adapters.register_loader("timestamptz",Moment)
    set_json_loads(read_json,db)
    return db


def plain(**more):
    """For a backup and for an update: rows as they are, and every moment written in UTC, whoever asks."""
    return psycopg.connect(password=secret("PGPASSWORD"),connect_timeout=5,options="-c TimeZone=UTC",**more)


class Zone:
    """Takes the zone from the request."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope,receive,send)
        sent = next((v for k,v in scope["headers"] if k == HEADER),b"").decode("latin-1")
        token = use(sent)
        try:
            await self.app(scope,receive,send)
        finally:
            _zone.reset(token)
