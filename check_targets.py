"""Used by check_targets.sh: every kind of target does the same things, and each mistake has a sentence of its own."""
import os
import subprocess
import sys

import targets
from targets import Target, Trouble

smb = dict(kind="smb",server="127.0.0.1",share="stars",folder="rook",account="dome",password="made-up-pass")
nfs = dict(kind="nfs",server="127.0.0.1",share="/srv/nfs",folder="rook")
if sys.argv[1:] == ["prepare"]:
    with targets.Nfs(dict(nfs,folder="")) as n:
        for name,mode in ((b"/rook",0o777),(b"/closed",0o700)):
            n.ask("mkdir",name); n.ask("chmod",name,mode)
    sys.exit()


if sys.argv[1:] == ["carry"]:
    # Real backups go to each server and come back, and check_way_back.sh restores what came back.
    for t,name in ((smb,"rooksaga-0.0.1-2027-01-01-0100.tar.age"),(nfs,"rooksaga-0.0.1-2027-01-01-0100-not-encrypted.tar.gz")):
        with Target(t) as target, open("/carry/to-"+t["kind"],"rb") as f, open("/carry/from-"+t["kind"],"wb") as back:
            target.put(name,iter(lambda:f.read(70001),b"")); back.writelines(target.read(name)); target.remove(name)
    sys.exit()


def refused(word, t, do=lambda t:t.test()):
    try:
        with Target(t) as target:
            do(target)
    except Trouble as e:
        assert word in str(e) and "made-up" not in str(e), (word,str(e))
        return
    raise SystemExit("not refused: "+word)


for t in (smb,nfs):
    with Target(t) as target:
        target.test(); target.test()
        assert target.names() == {}, "the test left something"
        # More than one piece, and no piece ends where the next one of the network does.
        pieces = [os.urandom(200001) for _ in range(4)]
        assert target.put("rooksaga-a.tar.age",iter(pieces)) == 800004 and b"".join(target.read("rooksaga-a.tar.age")) == b"".join(pieces)
        assert target.names() == {"rooksaga-a.tar.age":800004}
        for word,do in (("never replaces",lambda:target.put("rooksaga-a.tar.age",[b"x"])),("only files that it made",lambda:target.remove("../letter")),("only files that it made",lambda:target.put("letter",[b"x"]))):
            try:
                do(); raise SystemExit("not refused: "+word)
            except Trouble as e:
                assert word in str(e), e

        def stops():
            yield b"half"
            raise RuntimeError("stop")
        try:
            target.put("rooksaga-b.tar.age",stops()); raise SystemExit("half a file")
        except RuntimeError as e:
            assert str(e) == "stop"
        assert set(target.names()) == {"rooksaga-a.tar.age"}
        target.remove("rooksaga-a.tar.age"); assert target.names() == {}
# A folder that has room for the test and not for a backup. Nothing of it stays.
with Target(smb | dict(folder="small")) as target:
    try:
        target.put("rooksaga-d.tar.age",(os.urandom(100000) for _ in range(30))); raise SystemExit("a full target took a backup")
    except Trouble as e:
        assert "is full" in str(e), e
    assert target.names() == {}
# The tool of the library reads the same that Rooksaga wrote.
with Target(nfs) as target:
    raw = os.urandom(300001); target.put("rooksaga-c.tar.age",[raw])
    assert subprocess.run(["nfs-cat","nfs://127.0.0.1/srv/nfs/rook/rooksaga-c.tar.age"],capture_output=True).stdout == raw
    target.remove("rooksaga-c.tar.age")
refused("this account or password",smb | dict(password="made-up-guess")); refused("no share with this name",smb | dict(share="moon")); refused("no such folder",smb | dict(folder="nowhere"))
refused("may not write",smb | dict(folder="closed")); refused("does not answer on port 445",smb | dict(server="nobody.invalid")); refused("name of the share only",smb | dict(share="stars/rook"))
refused("no such path",nfs | dict(share="/srv/moon")); refused("no such folder",nfs | dict(folder="nowhere")); refused("may not write",nfs | dict(folder="closed")); refused("not known here",nfs | dict(server="nobody.invalid"))
for t in (smb,nfs):
    refused("plain path",t | dict(folder="../etc")); refused("address of the server only",t | dict(server="a/b?c"))
print("Every kind of target works")
