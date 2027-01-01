"""A backup of Rooksaga itself, and the way back.

One file holds everything: the tables, the private files, the main key and the settings of the installation. It is encrypted for a
recovery key that only a person has. An administrator can choose a plain tar.gz instead, without or with what opens other
systems: the private files, the main key and the secret settings. Rooksaga keeps the public half, so it can make backups and open none. The format is age, so the
file opens without Rooksaga too:  age -d -i recovery-key.txt FILE | tar x

  about.json          the version, the build and the steps of the database, first
  tables/NAME/0001    the rows as PostgreSQL writes them
  private/ key/       the files as they lie on the disk
  settings.json       what the installation was started with
  end.json            rows and checksums, last. Without it a backup is not complete

A restore makes the database with the same numbered steps up to the version of the backup, puts the rows in and then takes the steps
that came later. So an older backup is converted by the steps that every update takes.

Before a step that does more than add, the last build is kept for good, and bridges.json names it. A backup that is older than such a
build goes through it first: restore.sh starts it without a network, and it makes a newer backup out of the old one."""
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import threading

from psycopg import sql

from core.migrate import Stopped
from core import HERE, vault
from core.rights import manager

FORMAT, PART = 1, 4*1024*1024
# What an administrator can choose, and how the file ends then.
WAYS = {"encrypted":".tar.age","open":"-not-encrypted.tar.gz","open-with-passwords":"-not-encrypted-with-passwords.tar.gz"}
# Who is signed in at this moment is no knowledge. Everybody signs in again after a restore. No password is in a backup either,
# not even as a checksum: a restored installation with a local account shows the setup page once more, and the account is the same.
LEFT_OUT = {"schema_versions","login_session","local_account"}
SETTINGS = ("APP_STORE_TENANT","APP_STORE_ADMIN","KNOWLEDGE_AGENT","GRAPH_AGENTS","OPENROUTER_API_KEY","NODE64_URL","NODE64_MCP_TOKEN","AUTH_PLUGIN","ACCOUNTS","TZ",
            *("OIDC_"+n for n in ("ISSUER","ORIGIN","CLIENT_ID","CLIENT_SECRET","GROUP","READER_GROUP","REVIEWER_GROUP","EDITOR_GROUP","ADMIN_GROUP","AGENT_GROUP","TENANT")))
HIDDEN = {"ACCOUNTS","OPENROUTER_API_KEY","NODE64_MCP_TOKEN","OIDC_CLIENT_SECRET"}
SECRET = re.compile(r"AGE-SECRET-KEY-1[A-Z0-9]{58}")


class Refused(ValueError):
    """Said to a person as it stands. It never holds a key or a row."""


class Older(Exception):
    """The backup has to go through a kept build first."""


def bridges():
    """The builds that are kept, each with the step that came after it."""
    return json.loads((HERE/"bridges.json").read_text())


def steps():
    """The numbered steps of the database that this build knows, with their checksums."""
    return [dict(file=p.name,digest=sha256(p.read_bytes()).hexdigest()) for p in sorted(HERE.glob("[0-9][0-9][0-9].sql"))]


def build():
    return dict(version=os.getenv("BUILD_VERSION","local"),revision=os.getenv("BUILD_REVISION","local"))


def new_key():
    """Both halves. The caller shows the secret one once and keeps the public one."""
    said = subprocess.run(["age-keygen"],capture_output=True,text=True,check=True).stdout
    secret = SECRET.search(said).group()
    return secret, public(secret)


def public(secret):
    """The public half of a key that a person gives. None if it is no key."""
    found = SECRET.search((secret or "").upper())
    if not found:
        return None
    done = subprocess.run(["age-keygen","-y"],input=found.group()+"\n",capture_output=True,text=True)
    return done.stdout.strip() if done.returncode == 0 else None


def tables(db):
    return [r[0] for r in db.execute("""SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relkind='r' ORDER BY 1""").fetchall() if r[0] not in LEFT_OUT]


def columns(db, table):
    return [r[0] for r in db.execute("SELECT attname FROM pg_attribute WHERE attrelid=%s::regclass AND attnum>0 AND NOT attisdropped AND attgenerated='' ORDER BY attnum",("public."+table,)).fetchall()]


def pack(db, out, whole=True):
    """Everything into one stream, from one moment. Not `whole` leaves out what would open other systems. `db` returns plain rows and has not asked anything yet."""
    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    tar, end = tarfile.open(fileobj=out,mode="w|"), dict(tables={},files={})

    def put(name, raw):
        entry = tarfile.TarInfo(name)
        entry.size, entry.mode, entry.mtime = len(raw), 0o600, int(datetime.now(timezone.utc).timestamp())
        tar.addfile(entry,io.BytesIO(raw))

    def note(value):
        return json.dumps(value,ensure_ascii=False,indent=1).encode()

    put("about.json",note(dict(format=FORMAT,made=datetime.now(timezone.utc).isoformat(timespec="seconds"),whole=whole,**build(),steps=steps())))
    for table in tables(db):
        names, seen, held, number = columns(db,table), sha256(), bytearray(), 0
        with db.cursor().copy(sql.SQL("COPY {} ({}) TO STDOUT").format(sql.Identifier(table),sql.SQL(",").join(map(sql.Identifier,names)))) as rows:
            for piece in rows:
                held += piece
                seen.update(piece)
                if len(held) >= PART:
                    number += 1
                    put(f"tables/{table}/{number:04}",bytes(held))
                    held.clear()
        if held:
            number += 1
            put(f"tables/{table}/{number:04}",bytes(held))
        count = db.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))).fetchone()[0]
        end["tables"][table] = dict(rows=count,columns=names,digest=seen.hexdigest())
    # Nobody changes the main key while its files are read.
    with vault.alone():
        for kind, where in (("private",vault.folder()),("key",vault.place())) if whole else ():
            for path in vault.files(where) if where else []:
                if path.name == "lock":
                    continue
                raw = path.read_bytes()
                put(f"{kind}/{path.name}",raw)
                end["files"][f"{kind}/{path.name}"] = sha256(raw).hexdigest()
    # A demo is one only on this server. Restored elsewhere it would open the records to everybody.
    put("settings.json",note({n:os.environ[n] for n in SETTINGS if os.getenv(n) and (whole or n not in HIDDEN) and (n,os.environ[n]) != ("AUTH_PLUGIN","demo")}))
    put("end.json",note(end))
    tar.close()
    return dict(rows=sum(t["rows"] for t in end["tables"].values()),tables=len(end["tables"]),files=len(end["files"]))


def sealed(recipient, connect, done=lambda facts: None, whole=True):
    """The file, piece by piece, encrypted if there is a recipient. It never lies on the disk of the server, neither open nor closed.
    `done` hears about it only if the whole file went out."""
    age = subprocess.Popen(["age","-r",recipient] if recipient else ["gzip","-c"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    result, seen, size = {}, sha256(), 0

    def fill():
        try:
            with connect() as db, age.stdin as out:
                result["facts"] = pack(db,out,whole)
        except Exception as e:
            result["error"] = e
            age.kill()

    writer = threading.Thread(target=fill,daemon=True)
    writer.start()
    try:
        while piece := age.stdout.read(256*1024):
            seen.update(piece)
            size += len(piece)
            yield piece
        writer.join()
        if age.wait() or "error" in result:
            # The answer breaks off here, so that no browser takes half a file for a whole one.
            raise RuntimeError("The backup could not be finished") from result.get("error")
        done(dict(result["facts"],bytes=size,digest=seen.hexdigest()))
    finally:
        age.kill()
        age.stdout.close()


def encrypted(source):
    with open(source,"rb") as f:
        return f.read(21) == b"age-encryption.org/v1"


def restore(source, secret, db, provision, migrate, folders):
    """Everything back into an empty database and empty folders. All of the database comes in one step or not at all."""
    closed = encrypted(source)
    if closed and not secret:
        raise Refused("This backup is encrypted. It needs the recovery key, which begins with AGE-SECRET-KEY-1.")
    age = subprocess.Popen(["age","-d","-i","/dev/stdin",str(source)] if closed else ["gzip","-dc",str(source)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    if closed:
        age.stdin.write(secret.encode()+b"\n")
    age.stdin.close()
    if db.execute("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='r'").fetchone()[0]:
        raise Refused("This database is not empty. Restore into a new installation.")
    if any(vault.files(f) for f in folders.values()):
        raise Refused("The private folder or the folder of the main key is not empty. Restore into a new installation.")
    try:
        tar = tarfile.open(fileobj=age.stdout,mode="r|")
        first = tar.next()
    except tarfile.TarError:
        raise Refused("This key does not open this file, or the file is damaged." if closed else "This is not a backup of Rooksaga, or the file is damaged.") from None
    if not first or first.name != "about.json":
        raise Refused("This is not a backup of Rooksaga.")
    about, mine = json.load(tar.extractfile(first)), steps()
    if about.get("format") != FORMAT or len(about["steps"]) > len(mine):
        raise Refused(f"This backup is from the newer version {about['version']}. Install that version or a later one, and restore again.")
    if about["steps"] != mine[:len(about["steps"])]:
        raise Refused(f"The database of version {about['version']} was made in another way than this version knows.")
    # A kept build knows every step before the major one. A backup that has them all already needs no bridge.
    first = next((b for b in sorted(bridges(),key=lambda b:b["step"]) if len(about["steps"])+1 < int(b["step"][:3]) <= len(mine)),None)
    if first:
        raise Older(first)
    migrate(db,len(about["steps"]))
    known = tables(db)
    db.execute(sql.SQL("TRUNCATE {} RESTART IDENTITY").format(sql.SQL(",").join(map(sql.Identifier,known))))
    # The rows come in the order of the names of their tables, and a check between two of them would come too early.
    db.execute("SET LOCAL session_replication_role=replica")
    held, settings, end, seen = {}, {}, None, {}
    names = {t:columns(db,t) for t in known}
    current = copying = None

    def close():
        nonlocal current, copying
        if copying:
            copying.__exit__(None,None,None)
        current = copying = None

    try:
        for entry in tar:
            if entry.name == "about.json":
                continue
            kind, _, rest = entry.name.partition("/")
            raw = tar.extractfile(entry)
            if kind == "tables":
                table = rest.split("/")[0]
                if table not in names:
                    raise Refused("The backup holds a table that its version does not know.")
                if table != current:
                    close()
                    copying = db.cursor().copy(sql.SQL("COPY {} ({}) FROM STDIN").format(sql.Identifier(table),sql.SQL(",").join(map(sql.Identifier,names[table]))))
                    into, current = copying.__enter__(), table
                    seen[table] = sha256()
                while piece := raw.read(256*1024):
                    into.write(piece)
                    seen[table].update(piece)
                continue
            close()
            if kind in folders and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*",rest):
                held[entry.name] = raw.read()
            elif entry.name == "settings.json":
                settings = json.load(raw)
            elif entry.name == "end.json":
                end = json.load(raw)
            else:
                raise Refused("The backup holds something that Rooksaga does not know.")
        close()
        while age.stdout.read(65536):
            pass
    except tarfile.TarError:
        end = None
    if age.wait() or end is None:
        raise Refused("The file is damaged or not complete. Nothing was restored.")
    counted = {t:db.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(t))).fetchone()[0] for t in known}
    empty = sha256().hexdigest()
    if (counted != {t:v["rows"] for t,v in end["tables"].items()} or {n:sha256(raw).hexdigest() for n,raw in held.items()} != end["files"]
            or any((seen[t].hexdigest() if t in seen else empty) != v["digest"] or v["columns"] != names[t] for t,v in end["tables"].items())):
        raise Refused("What came in is not what the backup says about itself. Nothing was restored.")
    db.execute("SET LOCAL session_replication_role=origin")
    # The next number of each table comes after the highest one.
    for table, column in db.execute("SELECT c.relname,a.attname FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='r' AND a.attnum>0 AND pg_get_serial_sequence('public.'||quote_ident(c.relname),a.attname) IS NOT NULL").fetchall():
        db.execute(sql.SQL("SELECT setval(pg_get_serial_sequence({},{}),coalesce(max({}),0)+1,false) FROM {}").format("public."+table,column,sql.Identifier(column),sql.Identifier(table)))
    later = mine[len(about["steps"]):]
    before = len(known)
    try:
        migrate(db)
    except Exception as e:
        where = f"at the step {e}" if isinstance(e,Stopped) else f"with {type(e).__name__}"
        raise Refused(f"The data of version {about['version']} could not be converted. It stopped {where}. Nothing was restored.") from e
    # A copy must not write into the backups of the installation that it came from, or clean up there. A person turns it on again.
    db.execute("""INSERT INTO rescue_event(tenant,action,body,actor) SELECT tenant,'target',body||'{"on":false,"restored":true}','restore' FROM
        (SELECT DISTINCT ON (tenant) * FROM rescue_event WHERE action='target' ORDER BY tenant,id DESC) t WHERE body->>'on'='true'""")
    provision(db)
    for name, raw in held.items():
        kind, _, file = name.partition("/")
        target = folders[kind]/file
        with open(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
            f.write(raw)
    return dict(version=about["version"],made=about["made"],rows=sum(counted.values()),tables=before,files=len(held),converted=[s["file"] for s in later],settings=settings,whole=about["whole"])


def told(db, tenant):
    """Whether backups are encrypted, the key that counts now, whether a person proved to have the other half, and what was made."""
    way = db.execute("SELECT body,actor,recorded_at AS at FROM rescue_event WHERE tenant=%s AND action='way' ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    key = db.execute("SELECT id,recipient,actor,recorded_at AS at FROM rescue_event WHERE tenant=%s AND action='key' ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    checked = key and db.execute("SELECT actor,recorded_at AS at FROM rescue_event WHERE tenant=%s AND action='checked' AND recipient=%s ORDER BY id DESC LIMIT 1",(tenant,key["recipient"])).fetchone()
    made = db.execute("""SELECT body,actor,recorded_at AS at,recipient IS NOT NULL AS encrypted,recipient IS NOT DISTINCT FROM %s AS present
        FROM rescue_event WHERE tenant=%s AND action='made' ORDER BY id DESC LIMIT 10""",(key and key["recipient"],tenant)).fetchall()
    return dict(way=way["body"]["way"] if way else "encrypted",key=key,checked=checked,made=made)


def ready(now):
    """A backup can be made: it is open by choice, or a person has shown that they have the key."""
    return now["way"] != "encrypted" or bool(now["checked"])


def name_now(now):
    """The name of a file made at this moment, and for whom it is encrypted."""
    return f"rooksaga-{build()['version']}-{datetime.now(timezone.utc):%Y-%m-%d-%H%M}{WAYS[now['way']]}", now["key"]["recipient"] if now["way"] == "encrypted" else None


def register_rescue(app, identity, connect):
    from fastapi import Depends, HTTPException
    from fastapi.responses import FileResponse, StreamingResponse
    from psycopg.types.json import Jsonb
    from typing import Literal
    from pydantic import BaseModel, ConfigDict, Field
    from core import clock

    class Key(BaseModel):
        model_config = ConfigDict(extra="forbid",strict=True)
        key: str = Field(max_length=4000)

    class Way(BaseModel):
        model_config = ConfigDict(extra="forbid",strict=True)
        way: Literal["encrypted","open","open-with-passwords"]

    def administrator(user=Depends(identity)):
        # The file holds the whole installation, also the settings of the sign-in.
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    def write(db, user, action, recipient, body=None):
        db.execute("INSERT INTO rescue_event(tenant,action,recipient,body,actor) VALUES (%s,%s,%s,%s,%s)",(user.tenant,action,recipient,Jsonb(body or {}),user.subject))

    @app.get("/rescue.js")
    def script(user=Depends(identity)):
        return FileResponse("rescue.js",media_type="text/javascript")

    @app.get("/settings/backup")
    def show(user=Depends(administrator)):
        with connect() as db:
            now = told(db,user.tenant)
            whole = db.execute("SELECT pg_database_size(current_database()) AS n").fetchone()["n"]
        return dict(now,whole=whole,**build())

    @app.post("/settings/backup/way")
    def choose(w:Way,user=Depends(administrator)):
        with connect() as db:
            write(db,user,"way",None,w.model_dump())
        return dict(said={"encrypted":"New backups are encrypted.","open":"New backups are not encrypted and hold no passwords.","open-with-passwords":"New backups are not encrypted and hold the passwords."}[w.way])

    @app.post("/settings/backup/key")
    def make_key(user=Depends(administrator)):
        """The secret half is in this one answer and nowhere else."""
        secret, recipient = new_key()
        with connect() as db:
            write(db,user,"key",recipient)
        return dict(key=secret,recipient=recipient)

    @app.post("/settings/backup/check")
    def check(k:Key,user=Depends(administrator)):
        given = public(k.key)
        if not given:
            raise HTTPException(422,"This is no recovery key. It begins with AGE-SECRET-KEY-1 and has 74 characters.")
        with connect() as db:
            now = told(db,user.tenant)["key"]
            if not now or now["recipient"] != given:
                raise HTTPException(422,"This is a recovery key, but not the present one. It may open older backups.")
            write(db,user,"checked",given)
        return dict(said="The key is right. It opens the backups made since "+now["at"].date().isoformat()+".")

    @app.get("/settings/backup/file")
    def download(user=Depends(administrator)):
        with connect() as db:
            now = told(db,user.tenant)
        if not ready(now):
            raise HTTPException(409,"First make a recovery key and enter it once.")
        name, recipient = name_now(now)

        def done(facts):
            with connect() as db:
                write(db,user,"made",recipient,dict(facts,name=name,version=build()["version"],way="download",passwords=now["way"] != "open"))
        return StreamingResponse(sealed(recipient,clock.plain,done,now["way"] != "open"),media_type="application/octet-stream",
                                 headers={"Content-Disposition":f'attachment; filename="{name}"',"Cache-Control":"no-store"})


def command(bridge=False):
    """Used by restore.sh: the key comes on the standard input, the file lies in /restore. As a bridge it makes a newer backup of it,
    which lies there for a moment and is not encrypted."""
    from core import clock
    from core import migrate as steps_of
    where = Path("/restore")
    secret = SECRET.search(sys.stdin.read().upper())
    with clock.plain() as db:
        try:
            did = restore(where/"backup.age",secret and secret.group(),db,steps_of.provision,steps_of.migrate,dict(private=vault.folder(),key=Path(vault.PLACE)))
        except Older as e:
            (where/"bridge").write_text(e.args[0]["image"])
            print(f"This backup is older than a major change. It goes through version {e.args[0]['version']} first.")
            sys.exit(3)
        if bridge:
            db.commit()
            os.environ.update(did["settings"])
            with open(os.open(where/"next",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as f:
                f.writelines(sealed(None,clock.plain,whole=did["whole"]))
            print(f"Version {build()['version']} converted {did['rows']} rows and {did['files']} private files.")
            return
        with open(os.open(where/"settings.env",os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o644),"w") as f:
            f.writelines(f"{k}='{v}'\n" for k,v in did["settings"].items() if "'" not in v and "\n" not in v)
    print(f"Restored: version {did['version']} from {did['made']}, {did['rows']} rows in {did['tables']} tables, {did['files']} private files.")
    if not did["whole"]:
        print("The backup holds no passwords. Start Rooksaga, open emergency access with: bash emergency.sh. Then set up the sign-in and connect the apps again.")
    if did["converted"]:
        print(f"Converted to {build()['version']} with {len(did['converted'])} later steps.")


if __name__ == "__main__":
    try:
        command(sys.argv[1:] == ["bridge"])
    except Refused as e:
        sys.exit(str(e))
