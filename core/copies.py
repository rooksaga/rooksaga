"""A copy of the whole database before an update converts it, and the way back to that copy.

PostgreSQL makes it as a second database beside the first one, so it holds every row exactly as it was, and it costs one line. The
application cannot open it. The last three stay. A backup under Settings is something else: it lies on another machine.

  docker compose run --rm migrate python copies.py          lists the copies and changes nothing
  docker compose run --rm migrate python copies.py NAME     makes this copy the database again. What was the database becomes a copy.

The database remembers in its comment which version it had last, and how old a version may be that can still read it."""
from datetime import datetime, timezone
import json
import os
import re
import sys
import time

import psycopg
from psycopg import sql

from core import clock

LIVE, KEPT = "postgres", 3
NAME = re.compile(r"copy_[0-9]{8}_[0-9]{6}")


def opened():
    return clock.plain(dbname=LIVE)


def beside():
    """To copy or rename the database, nobody may be connected to it, also not the one who does it."""
    return clock.plain(dbname="template1",autocommit=True)


def note(conn, name=LIVE):
    """version: which one the database had last. since: the last step that did more than add. A version that knows it can read everything."""
    said = conn.execute("SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=%s",(name,)).fetchone()
    try:
        return dict(json.loads(said[0]))
    except (TypeError,ValueError):
        return {}


def write(conn, name, value):
    conn.execute(sql.SQL("COMMENT ON DATABASE {} IS {}").format(sql.Identifier(name),sql.Literal(json.dumps(value))))


def listed(conn):
    """The copies, the newest first."""
    return sorted((r[0] for r in conn.execute("SELECT datname FROM pg_database").fetchall() if NAME.fullmatch(r[0])),reverse=True)


def fresh():
    return f"copy_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}"


def said(conn, name):
    at = datetime.strptime(name,"copy_%Y%m%d_%H%M%S")
    return f"{name}  version {note(conn,name).get('version','not known')}, from {at.day} {at:%B %Y, %H:%M} UTC"


def alone(conn, action):
    """Does it while nobody is connected to the database. PostgreSQL asks for that, and the application connects again by itself."""
    for left in reversed(range(20)):
        conn.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()",(LIVE,))
        try:
            return action()
        except psycopg.errors.ObjectInUse:
            if not left:
                raise
            time.sleep(0.5)


def make(conn):
    """Returns the name. If something goes wrong, PostgreSQL takes away what it began."""
    name = fresh()
    alone(conn,lambda: conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE {} STRATEGY file_copy").format(sql.Identifier(name),sql.Identifier(LIVE))))
    conn.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
    write(conn,name,note(conn))
    return name


def drop(conn, name):
    conn.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def tidy(conn):
    for name in listed(conn)[KEPT:]:
        drop(conn,name)


def back(conn, name):
    """Both change their names in one step, so there is no moment without a database and nothing is deleted."""
    aside = fresh()

    def swap():
        with conn.transaction():
            for old, new, right in ((LIVE,aside,"REVOKE CONNECT ON DATABASE {} FROM PUBLIC"),(name,LIVE,"GRANT CONNECT ON DATABASE {} TO PUBLIC")):
                conn.execute(sql.SQL("ALTER DATABASE {} RENAME TO {}").format(sql.Identifier(old),sql.Identifier(new)))
                conn.execute(sql.SQL(right).format(sql.Identifier(new)))
    alone(conn,swap)
    return aside


def main(wanted):
    with beside() as conn:
        there = listed(conn)
        if not wanted:
            print("\n".join(["Copies of the database:",*("  "+said(conn,n) for n in there)]) if there else "There is no copy yet. An update makes one before it converts the database.")
            return
        if len(wanted) != 1 or wanted[0] not in there:
            sys.exit("There is no copy with this name. Without a name this command lists them.")
        aside = back(conn,wanted[0])
        version = note(conn).get("version")
    print(f"The database is the copy {wanted[0]} again. What was there until now is kept as {aside}.")
    print(f"Write the image of version {version or 'from before the update'} into .env as ROOKSAGA_IMAGE, and run: docker compose up -d")


if __name__ == "__main__":
    main(sys.argv[1:])
