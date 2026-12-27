"""Backups of an invented observatory come back, also older ones. Runs as the owner of the database: `docker compose run migrate`."""
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
from unittest.mock import patch

import psycopg

import clock
import migrate
import rescue

secret, recipient = rescue.new_key()
work = Path(tempfile.mkdtemp())
made = []


def connect(name="postgres", **more):
    return psycopg.connect(password=clock.secret("PGPASSWORD"),dbname=name,**more)


def fresh(name):
    with connect(autocommit=True) as db:
        db.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        db.execute(f"CREATE DATABASE {name}")
    made.append(name)
    return name


def folders(name):
    both = dict(private=work/name/"private",key=work/name/"key")
    for f in both.values():
        f.mkdir(parents=True)
    return both


def save(name, where, version="0.0.5", to=recipient, whole=True):
    os.environ.update(NODE64_PRIVATE_DIR=str(where["private"]),ROOKSAGA_KEY_DIR=str(where["key"]),BUILD_VERSION=version,APP_STORE_TENANT="observatory")
    target = work/f"{name}-{bool(to)}-{whole}"
    target.write_bytes(b"".join(rescue.sealed(to,lambda:connect(name),whole=whole)))
    return target


def back(file, name, key=secret, where=None):
    where = where or folders(name)
    with connect(name) as db:
        return rescue.restore(file,key,db,lambda db:None,migrate.migrate,where), where


def refused(file, name, word, key=secret):
    fresh(name)
    try:
        back(file,name,key)
    except rescue.Refused as e:
        assert word in str(e), str(e)
    else:
        raise SystemExit(f"{name} was not refused")
    with connect(name) as db:
        assert db.execute("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'").fetchone()[0] == 0, "something was left behind"
    assert not any((work/name/"private").iterdir()) and not any((work/name/"key").iterdir())


def dump(name):
    with connect(name) as db:
        return {t:sorted(str(r) for r in db.execute(f'SELECT * FROM "{t}"').fetchall()) for t in rescue.tables(db)}


try:
    # An installation some steps ago, with rows in odd shapes, a gap in the numbers, and private files.
    every, before = rescue.steps(), 55
    fresh("rk_old"); old = folders("rk_old")
    with connect("rk_old") as db:
        migrate.migrate(db,before)
        for n, body in enumerate((dict(name="Dome \u00f8 \\ \t tab"),dict(name="Line\nbreak",empty=None),dict(name="x"*50000)),1):
            db.execute("INSERT INTO inventory_revision(tenant,kind,ref,body,actor) VALUES ('observatory','item',%s,%s,'guide')",(f"{n:032x}",psycopg.types.json.Jsonb(body)))
        db.execute("DELETE FROM inventory_revision WHERE ref=%s",(f"{2:032x}",))
        db.execute("INSERT INTO login_session SELECT (jsonb_populate_record(NULL::login_session,'{}')).* WHERE false")
    (old["private"]/"telescope.json").write_bytes(b"RSV1 made up"); (old["key"]/"main").write_bytes(b"made up key")
    with patch.object(rescue,"steps",lambda:every[:before]):
        file = save("rk_old",old)
    fresh("rk_new")
    did, there = back(file,"rk_new")
    assert did["version"] == "0.0.5" and did["converted"] == [s["file"] for s in every[before:]] and did["settings"]["APP_STORE_TENANT"] == "observatory"
    a, b = dump("rk_old"), dump("rk_new")
    assert a["inventory_revision"] and all(b[t] == rows for t,rows in a.items() if t != "inventory_revision") and len(b["inventory_revision"]) == len(a["inventory_revision"]) == 2
    assert (there["private"]/"telescope.json").read_bytes() == b"RSV1 made up" and (there["key"]/"main").stat().st_mode & 0o77 == 0
    with connect("rk_new") as db:
        assert db.execute("SELECT count(*) FROM schema_versions").fetchone()[0] == len(every)
        last = db.execute("SELECT max(revision) FROM inventory_revision").fetchone()[0]
        new = db.execute("INSERT INTO inventory_revision(tenant,kind,ref,body,actor) VALUES ('observatory','item',%s,'{}','guide') RETURNING revision",("f"*32,)).fetchone()[0]
        assert new == last+1, "a number would be used twice"
    # The present version comes back exactly, and again from its own backup.
    file = save("rk_new",there,"0.0.6"); fresh("rk_same"); did, _ = back(file,"rk_same")
    assert not did["converted"] and dump("rk_same") == dump("rk_new")

    # Without encryption the rows are the same, and nothing private comes along.
    bare = save("rk_new",there,"0.0.6",None,False); fresh("rk_bare"); did, empty = back(bare,"rk_bare",None)
    assert not did["whole"] and not did["files"] and dump("rk_bare") == dump("rk_new") and not any(empty["private"].iterdir())
    half = work/"half.gz"; half.write_bytes(bare.read_bytes()[:-1000]); refused(half,"rk_no7","damaged",None)
    # With passwords it brings the private files too, without a key.
    fresh("rk_more"); did, full = back(save("rk_new",there,"0.0.6",None,True),"rk_more",None)
    assert did["whole"] and (full["key"]/"main").read_bytes() == b"made up key"
    refused(file,"rk_no8","needs the recovery key",None)

    # The copy knows the target, and does not write there before a person turned it on.
    with connect("rk_new") as db:
        db.execute("INSERT INTO rescue_event(tenant,action,body,actor) VALUES ('observatory','target',%s,'guide')",(psycopg.types.json.Jsonb(dict(kind="smb",server="store.example",time="05:00",on=True)),))
    fresh("rk_two"); back(save("rk_new",there,"0.0.6"),"rk_two")
    says = lambda name:connect(name).execute("SELECT body FROM rescue_event WHERE action='target' ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert says("rk_new")["on"] and says("rk_two") == says("rk_new") | dict(on=False,restored=True)

    # On the first page: the new installation has a sign-in of its own, so the one of the backup stays out. Everything else comes back.
    import bring_back
    import oidc_plugin
    import vault
    fresh("rk_sso"); sso = folders("rk_sso")
    dirs = lambda w:os.environ.update(NODE64_PRIVATE_DIR=str(w["private"]),ROOKSAGA_KEY_DIR=str(w["key"]))
    dirs(sso)
    more = dict(AUTH_PLUGIN="oidc",APP_STORE_TENANT="observatory",APP_STORE_ADMIN="oidc:first",OIDC_ORIGIN="https://old.example.org",OIDC_CLIENT_SECRET="old and made up",TZ="Europe/Berlin")
    with connect("rk_sso") as db:
        migrate.migrate(db)
        db.execute("INSERT INTO inventory_revision(tenant,kind,ref,body,actor) VALUES ('observatory','item',%s,'{}','guide')",("a"*32,))
    with patch.dict(os.environ,more):
        oidc_plugin.save({"ORIGIN":"https://old.example.org"}); vault.write(vault.folder()/"dome","key of an app")
        moved = save("rk_sso",sso)
    for name, own, tenant, word in (("rk_own",True,None,None),("rk_its",False,None,None),("rk_else",True,"kitchen","APP_STORE_TENANT"),("rk_used",True,None,"in use already")):
        fresh(name); there = folders(name); dirs(there)
        with connect(name) as db:
            migrate.migrate(db)
            if name == "rk_used":
                db.execute("INSERT INTO inventory_revision(tenant,kind,ref,body,actor) VALUES ('kitchen','item',%s,'{}','guide')",("b"*32,))
        # The application made a main key at its start.
        vault.create("main"); first = (there["key"]/"main").read_bytes(); shutil.copy(moved,work/"backup")
        with patch.object(bring_back,"FOLDER",work), patch.object(migrate,"provision",lambda db:None):
            try:
                did = bring_back.bring(secret,lambda:connect(name),own,tenant); assert word is None
            except rescue.Refused as e:
                assert word and word in str(e), e
        with connect(name) as db:
            items = [r[0] for r in db.execute("SELECT DISTINCT tenant FROM inventory_revision").fetchall()]
            marks = db.execute("SELECT count(*) FROM integration_event WHERE app_id='setup'").fetchone()[0]
        if word:
            assert items == (["kitchen"] if name == "rk_used" else []) and (there["key"]/"main").read_bytes() == first and not vault.files(there["private"])
            continue
        kept = json.loads(vault.read(there["private"]/"settings"))
        assert items == ["observatory"] and marks == own and vault.read(there["private"]/"dome") == "key of an app"
        assert oidc_plugin.store_path("observatory").exists() != own and kept["APP_STORE_ADMIN"] == "oidc:first" and kept["TZ"] == "Europe/Berlin"
        assert ("OIDC_ORIGIN" in kept) == ("AUTH_PLUGIN" in kept) == ("OIDC_CLIENT_SECRET" in kept) == (not own)

    # What must not happen.
    refused(file,"rk_no1","does not open",rescue.new_key()[0])
    half = work/"half.age"; half.write_bytes(file.read_bytes()[:-1000]); refused(half,"rk_no2","damaged")
    raw = bytearray(file.read_bytes()); raw[len(raw)//2] ^= 1
    bad = work/"bad.age"; bad.write_bytes(raw); refused(bad,"rk_no3","damaged")
    with patch.object(rescue,"steps",lambda:every[:before]):
        refused(file,"rk_no4","newer version 0.0.6")
    with patch.object(rescue,"steps",lambda:[dict(every[0],digest="0"*64),*every[1:]]):
        refused(file,"rk_no5","in another way")
    try:
        back(file,"rk_same",where=dict(private=work/"x",key=work/"x")); raise SystemExit("an installation in use was overwritten")
    except rescue.Refused as e:
        assert "not empty" in str(e)
    # A later step fails: the message says so, and nothing is there.
    fresh("rk_no6"); real, calls = migrate.migrate, []

    def fails(db, until=None):
        if until is None:
            raise migrate.Stopped("061.sql")
        real(db,until)
    try:
        with connect("rk_no6") as db:
            rescue.restore(file,secret,db,lambda db:None,fails,folders("rk_no6")); raise SystemExit("a failed step was not seen")
    except rescue.Refused as e:
        assert "could not be converted" in str(e) and "at the step 061.sql" in str(e), e
    with connect("rk_no6") as db:
        assert db.execute("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'").fetchone()[0] == 0
    # A step that does not work says its name and nothing from the data.
    with tempfile.TemporaryDirectory() as d, patch.object(migrate,"__file__",d+"/migrate.py"), connect("rk_no6") as db:
        Path(d,"001.sql").write_text("SELECT 1/(length('made up secret')-14);")
        try:
            migrate.migrate(db); raise SystemExit("a step that fails was not seen")
        except migrate.Stopped as e:
            assert str(e) == "001.sql"
        db.rollback()

    # A kept build stands between this backup and the present version. It is named, and nothing is written before.
    kept = [dict(step="058.sql",version="0.0.5",image="kept"),dict(step="060.sql",version="0.0.6",image="later")]
    with patch.object(rescue,"steps",lambda:every[:before]):
        old_file = save("rk_old",old)
    for bridges,word in ((kept,"kept"),(kept[1:],"later"),([dict(kept[0],step="056.sql")],None),([dict(kept[0],step="099.sql")],None)):
        with patch.object(rescue,"bridges",lambda:bridges):
            name = fresh("rk_way"); shutil.rmtree(work/name,ignore_errors=True)
            try:
                back(old_file,name); assert word is None, "it did not take the kept build"
            except rescue.Older as e:
                assert e.args[0]["image"] == word
                with connect(name) as db:
                    assert not rescue.tables(db)

    # A sample of each release, with invented data. Every later version brings all of them back, with the same counts.
    samples = sorted(Path("/samples").glob("*.tar.gz")); assert samples, "the samples are missing"
    for n, file in enumerate(samples):
        with tarfile.open(file) as tar:
            end, about = (json.load(tar.extractfile(x)) for x in ("end.json","about.json"))
        name = fresh(f"rk_sample{n}"); did, _ = back(file,name,None)
        assert file.name.startswith(f"rooksaga-{about['version']}-") and did["rows"] == sum(v["rows"] for v in end["tables"].values()) > 500, file.name
        with connect(name) as db:
            now = {t:db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in end["tables"]}
            # A copy does not write into the backups of the installation it came from: one row turns that off.
            now["rescue_event"] -= db.execute("SELECT count(*) FROM rescue_event WHERE actor='restore' AND body->>'on'='false'").fetchone()[0]
        assert now == {t:v["rows"] for t,v in end["tables"].items()}, file.name
    print(f"{len(samples)} samples of earlier versions come back")
    print("Backups come back")
finally:
    with connect(autocommit=True) as db:
        for name in made:
            db.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
