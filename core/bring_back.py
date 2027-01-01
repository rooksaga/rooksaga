"""Restore a backup from the first page of an empty installation.

Two programs share the work. The application takes the code, the file and the recovery key from the browser. It may not write a
whole database, so it hands them to a helper, which may. The helper starts with the installation, and it ends for good as soon as
the installation is in use. It has no way in from the network: the two meet in a folder that only they have.

The file waits in that folder as it came, encrypted. The recovery key only goes through the memory of both."""
import json
import os
from pathlib import Path
import signal
import socket
import threading
import time

from core import rescue, settings, vault

FOLDER = Path("/var/lib/rooksaga-handover")
LOOKS, STAYS = 3, 5
# Tables that a new installation fills by itself, also when people only sign in. A row anywhere else means that somebody uses it.
OWN = {"schema_versions","integration_event","login_session","account_role","known_account","signin_group","signin_member","signin_reading"}
# What says who may come in. If the new installation has a sign-in of its own, all of this stays out of the backup.
SIGN_IN = ("AUTH_PLUGIN","ACCOUNTS","OIDC_")
OWN_SIGN_IN = "restored with its own sign-in"
BY_HAND = "Use the command on the server instead: bash restore.sh. RESTORE.md has the steps."


def door():
    return FOLDER/"door"


def file():
    return FOLDER/"backup"


# The helper


def in_use(db):
    """Whether anything is here that a restore would replace. `db` returns plain rows. The application sees fewer tables than the owner.
    The sign-in that somebody chose on the first page does not count, because the choice how to begin comes after it."""
    from psycopg import sql
    names = [r[0] for r in db.execute("SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='r' AND has_table_privilege(c.oid,'SELECT')").fetchall()]
    return any(db.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier(n))).fetchone() for n in sorted(names) if n not in OWN) or any(p.name != settings.NAME for p in vault.files(vault.folder()))


def emptied(db):
    """The tables of the new installation go, in the same step in which the ones of the backup come."""
    db.execute("DROP SCHEMA public CASCADE")
    db.execute("CREATE SCHEMA public AUTHORIZATION pg_database_owner")
    db.execute("GRANT USAGE ON SCHEMA public TO PUBLIC")


def without_sign_in(db, did):
    """The new installation has a sign-in of its own, and the one of the backup leads to another address. The rest stays, also the
    name of the first administrator: the keys of some apps are kept under it."""
    from psycopg.types.json import Jsonb
    from core.oidc_plugin import store_path
    tenant = did["settings"].get("APP_STORE_TENANT")
    store_path(tenant).unlink(missing_ok=True)
    db.execute("INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings) VALUES (%s,'setup','restore','change',true,true,%s)",(tenant,Jsonb(dict(what=OWN_SIGN_IN))))
    did["settings"] = {k:v for k,v in did["settings"].items() if not k.startswith(SIGN_IN)}


def bring(secret, connect, own=False, tenant=None):
    """Everything back or nothing changed. `own` says that this installation has a sign-in already, `tenant` what .env calls it."""
    from core import migrate
    found = rescue.SECRET.search((secret or "").upper())
    folders = dict(private=vault.folder(),key=vault.place())
    # The application may have made a main key already, and somebody may have chosen the sign-in. The key of the backup takes the
    # place of this one, and the sign-in is written again with it.
    mine = settings.chosen() if own else {}
    before = {p:p.read_bytes() for where in folders.values() for p in vault.files(where)}
    try:
        with connect() as db:
            if in_use(db):
                raise rescue.Refused("This installation is in use already. Restore into a new one.")
            emptied(db)
            for path in before:
                path.unlink()
            did = rescue.restore(file(),found and found.group(),db,migrate.provision,migrate.migrate,folders)
            if tenant and tenant != did["settings"].get("APP_STORE_TENANT"):
                raise rescue.Refused("APP_STORE_TENANT in .env is not the one of the backup, so everything would be there and nobody could see it. Take the line out of .env, start again with docker compose up -d, and restore once more.")
            if own:
                without_sign_in(db,did)
            settings.keep(did["settings"] | mine)
        return did
    except BaseException:
        for where in folders.values():
            for path in vault.files(where):
                path.unlink()
        for path, raw in before.items():
            with open(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
                f.write(raw)
        raise


def told(did, own=False):
    """For the person in front of the page."""
    text = f"Version {did['version']} from {did['made'][:10]} is back, with {did['rows']} rows and {did['files']} private files."
    if own and not did["whole"]:
        text += " This backup holds no passwords, so connect the apps again."
    elif not did["whole"]:
        text += " This backup holds no passwords. Open emergency access on the server with: bash emergency.sh. Then set up the sign-in and connect the apps again."
    return text


def answered(said, connect):
    if not said.get("restore"):
        return {"ready":True}
    try:
        own = bool(said.get("own"))
        did = bring(said.get("key"),connect,own,said.get("tenant"))
        # Without passwords only the emergency access opens the door.
        return {"done":told(did,own),"next":"/" if own or did["whole"] else "/emergency"}
    except rescue.Refused as e:
        return {"failed":str(e)}
    except rescue.Older as e:
        return {"failed":f"This backup is older than a major change and goes through version {e.args[0]['version']} first. {BY_HAND}"}
    except Exception as e:
        return {"failed":f"It stopped with {type(e).__name__}. Nothing was changed."}
    finally:
        file().unlink(missing_ok=True)


def helper(connect):
    """Waits for one backup. Returns as soon as there is nothing left to do."""
    def over():
        with connect() as db:
            return in_use(db)
    for path in (file(),door()):
        path.unlink(missing_ok=True)
    if over():
        return "This installation is in use. There is nothing to restore."
    with socket.socket(socket.AF_UNIX) as s:
        s.bind(str(door()))
        os.chmod(door(),0o600)
        s.listen(4)
        s.settimeout(LOOKS)
        try:
            while True:
                try:
                    c, _ = s.accept()
                except TimeoutError:
                    if over():
                        return "This installation is in use now. There is nothing to restore."
                    continue
                with c:
                    c.settimeout(LOOKS)
                    try:
                        with c.makefile("rwb") as f:
                            answer = answered(json.loads(f.readline(10000)),connect)
                            c.settimeout(None)
                            f.write(json.dumps(answer).encode()+b"\n")
                    except (OSError,ValueError):
                        continue
                if "done" in answer:
                    return "The backup is back."
        finally:
            for path in (file(),door()):
                path.unlink(missing_ok=True)


# The application


def ask(said, wait):
    """An answer of the helper, or None if it is not there."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(LOOKS)
            s.connect(str(door()))
            s.settimeout(wait)
            with s.makefile("rwb") as f:
                f.write(json.dumps(said).encode()+b"\n")
                f.flush()
                return json.loads(f.readline())
    except (OSError,ValueError):
        return None


def waits():
    return bool(ask({},LOOKS))


def leave():
    """Ends the application. Docker starts it again, and then it knows the settings that came back."""
    time.sleep(STAYS)
    os.kill(os.getpid(),signal.SIGTERM)


class Job:
    """One restore at a time. Whoever has the ticket may send the file and ask how it goes."""
    def __init__(self):
        self.lock, self.ticket, self.state = threading.Lock(), None, {"state":"open"}

    def runs(self):
        return self.state["state"] in ("comes","works","done")

    def start(self, key):
        self.state = {"state":"works"}
        threading.Thread(target=self.work,args=(key,),daemon=True).start()

    def work(self, key):
        said = ask({"restore":True,"key":key,"own":"AUTH_PLUGIN" in settings.GIVEN or bool(settings.chosen()),"tenant":os.environ["APP_STORE_TENANT"] if "APP_STORE_TENANT" in settings.GIVEN else None},None) or {"failed":f"The helper that restores a backup stopped. {BY_HAND}"}
        if "done" in said:
            self.state = {"state":"done","text":said["done"],"next":said["next"]}
            leave()
        else:
            file().unlink(missing_ok=True)
            self.state = {"state":"failed","text":said["failed"]}


if __name__ == "__main__":
    from core import clock
    print(helper(clock.plain))
