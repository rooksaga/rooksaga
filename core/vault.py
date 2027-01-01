"""The one place that reads and writes private files: keys of connected apps, the sign-in, and what it needs to ask the provider.

Every file is encrypted with one main key (AES-256-GCM). The name of the file is part of the check, so a changed file or one
that was swapped with another is refused. The main key lies apart from the private folder, in a place of its own:

  main     the main key
  next     only while the main key is being changed
  sealed-… the private folder holds nothing unencrypted any more, so an unencrypted file there is refused from now on

An installation from before has no such place. It goes on as it was, and the App Store says so. Once a file is encrypted,
nothing is ever saved unencrypted again, also not if the main key is lost."""
import base64
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import logging
import os
from pathlib import Path
import secrets
import tempfile
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

log = logging.getLogger("rooksaga.vault")
MAGIC, ID, NONCE = b"RSV1", 8, 12
PLACE = "/var/lib/rooksaga-key"
HALF = ".new-"
# A new version encrypts what was there before only after it has run for a while. Until then the way back to the old one is open.
SETTLED = 300
started = time.monotonic()


class Hidden(str):
    """A key or a password. It works like any other text, but whoever prints the settings around it does not see it."""
    def __repr__(self):
        return "'hidden'"


def hide(settings):
    """The settings of one connection, safe to print."""
    return {k:Hidden(v) if k in ("secret","privacy","password","token") and isinstance(v,str) else v for k,v in settings.items()}


class Locked(ValueError):
    """A private file cannot be opened. The text names no key and no file."""


def folder():
    return Path(os.getenv("NODE64_PRIVATE_DIR","/var/lib/muninn-private"))


def place():
    """Where the main key belongs, or None. Without a volume of its own the key would be gone with the container."""
    chosen = os.getenv("ROOKSAGA_KEY_DIR")
    if chosen:
        return Path(chosen)
    # A volume that was made before the application had this folder belongs to somebody else. That is no place either.
    here = Path(PLACE)
    return here if os.path.ismount(here) and (os.access(here,os.W_OK) or (here/"main").exists()) else None


def name_of(key):
    return sha256(b"rooksaga main key"+key).digest()[:ID]


def load(name):
    here = place()
    try:
        key = base64.b64decode((here/name).read_bytes(),validate=True) if here else b""
    except (OSError,ValueError):
        return None
    return key if len(key) == 32 else None


def keys():
    """What opens a file, by its ID. Two only while the main key is being changed."""
    return {name_of(k):k for k in (load("main"),load("next")) if k}


def files(where):
    try:
        return sorted(p for p in where.iterdir() if p.is_file() and not p.is_symlink() and not p.name.startswith(HALF))
    except OSError:
        return []


def encrypted(path):
    try:
        with open(path,"rb") as f:
            return f.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def mark(where):
    here = place()
    return here and here/("sealed-"+sha256(str(where.resolve()).encode()).hexdigest()[:16])


def sealed(where):
    m = mark(where)
    return bool(m and m.exists()) or not place() and any(encrypted(p) for p in files(where))


def sync(where):
    handle = os.open(where,os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def put(path, raw):
    """All of it or nothing. The temporary file holds the same bytes, so never anything readable."""
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix=HALF,delete=False) as f:
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name,path)
        except BaseException:
            os.unlink(f.name)
            raise
    sync(path.parent)


def lock_up(key, path, plain):
    nonce = secrets.token_bytes(NONCE)
    head = MAGIC+name_of(key)
    return head+nonce+AESGCM(key).encrypt(nonce,plain,head+path.name.encode())


def open_up(path, raw):
    head, nonce, body = raw[:len(MAGIC)+ID], raw[len(MAGIC)+ID:len(MAGIC)+ID+NONCE], raw[len(MAGIC)+ID+NONCE:]
    key = keys().get(head[len(MAGIC):])
    if not key:
        raise Locked("The main key does not fit.")
    try:
        return AESGCM(key).decrypt(nonce,body,head+path.name.encode())
    except (InvalidTag,ValueError):
        raise Locked("A private file was changed.") from None


def read(path):
    """The text of a private file. Raises FileNotFoundError if there is none, and Locked if it cannot be opened."""
    for again in (True,False):
        raw = path.read_bytes()
        if not raw.startswith(MAGIC):
            if sealed(path.parent):
                raise Locked("A private file is not encrypted, although all of them have to be.")
            return raw.decode()
        try:
            return open_up(path,raw).decode()
        except Locked:
            # Just between two main keys the file is new already and the key before it is gone.
            if not again:
                raise


def text(path):
    """The same, or None if there is nothing that can be opened."""
    try:
        return read(path)
    except (OSError,ValueError):
        return None


@contextmanager
def alone():
    """Only one of saving, encrypting and changing the main key at a time."""
    here = place()
    if not here:
        yield
        return
    with os.fdopen(os.open(here/"lock",os.O_WRONLY|os.O_CREAT,0o600),"w") as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        yield


def create(name):
    """A new key in a file that only this program can read. An existing one is never replaced."""
    here = place()
    with tempfile.NamedTemporaryFile(dir=here,delete=False) as f:
        f.write(base64.b64encode(secrets.token_bytes(32)))
        f.flush()
        os.fsync(f.fileno())
    os.chmod(f.name,0o400)
    try:
        os.link(f.name,here/name)
    finally:
        os.unlink(f.name)
    sync(here)


def writer(where):
    """The key for saving, or None in an installation from before. The very first use creates the main key."""
    here = place()
    if here and not (here/"main").exists() and not (here/"next").exists() and not any(encrypted(p) for p in files(where)):
        create("main")
    key = load("next") or load("main")
    if not key and (here or any(encrypted(p) for p in files(where))):
        raise Locked("The main key is missing, so nothing can be saved. Put it back, or start with a new one in the App Store.")
    return key


def write(path, value):
    with alone():
        key = writer(path.parent)
        put(path,lock_up(key,path,value.encode()) if key else value.encode())


def remove(path):
    """Returns whether there was something. Not in the middle of a change of the main key, which would bring it back."""
    with alone():
        there = path.exists()
        path.unlink(missing_ok=True)
        return there


def over(where, key, known):
    """Encrypts everything in the folder with this key. Each file is opened again before the old one is replaced.
    What was encrypted with a main key that is lost stays as it is. Nobody can open it any more."""
    for path in files(where):
        raw = path.read_bytes()
        ours, by = raw.startswith(MAGIC), raw[len(MAGIC):len(MAGIC)+ID]
        if ours and (by == name_of(key) or by not in known):
            continue
        plain = open_up(path,raw) if ours else raw
        done = lock_up(key,path,plain)
        if open_up(path,done) != plain:
            raise Locked("A private file could not be encrypted.")
        put(path,done)


def seal(where=None):
    """Encrypts what an earlier version left unencrypted. It can stop at any file and go on with the next start."""
    where = where or folder()
    if not place() or sealed(where):
        return False
    with alone():
        key = writer(where)
        for path in files(where):
            if not encrypted(path):
                raw = path.read_bytes()
                done = lock_up(key,path,raw)
                if open_up(path,done) != raw:
                    raise Locked("A private file could not be encrypted.")
                put(path,done)
        mark(where).touch(mode=0o600)
        sync(place())
    log.info("Private files are encrypted")
    return True


def change(where=None):
    """A new main key. Until everything is encrypted with it, both open a file. After that the old one opens nothing."""
    where = where or folder()
    seal(where)
    with alone():
        here = place()
        if not here or not load("main"):
            raise Locked("The main key is missing, so it cannot be changed.")
        if not load("next"):
            create("next")
        finish(where,here)


def finish(where, here):
    before, after = load("main"), load("next")
    if not before or not after:
        raise Locked("The main key cannot be read. Nothing was changed.")
    over(where,after,{name_of(before),name_of(after)})
    os.replace(here/"next",here/"main")
    sync(here)


def start_over(where=None):
    """The main key is lost. A new one for what is saved from now on, and what was there has to be entered again."""
    where = where or folder()
    with alone():
        here = place()
        if not here:
            raise Locked("There is no place for a main key yet.")
        if load("main"):
            raise Locked("The main key is there. Nothing was changed.")
        # What is there cannot be read as a key, for example an empty file.
        (here/"main").unlink(missing_ok=True)
        if load("next"):
            os.replace(here/"next",here/"main")
        else:
            create("main")
        mark(where).touch(mode=0o600)
        sync(here)


def problems(where=None):
    """Names of files that are there and cannot be opened."""
    return [p.name for p in files(where or folder()) if text(p) is None]


def status(where=None):
    """none: from before, waiting: being switched, missing: no main key, partly: some files do not open, encrypted."""
    where = where or folder()
    if not place():
        return "missing" if any(encrypted(p) for p in files(where)) else "none"
    here, there = place(), files(where)
    if not keys() and (any(encrypted(p) for p in there) or (here/"main").exists()):
        return "missing"
    return "waiting" if not all(encrypted(p) for p in there) and not sealed(where) else "partly" if problems(where) else "encrypted"


def reason(where=None):
    """Why something cannot be opened, for a message."""
    return ("The main key is missing or cannot be read." if status(where) == "missing" else "It does not fit the main key, or the file was changed.")


def closed(path):
    """Whether something is saved there that cannot be opened."""
    return path.is_file() and text(path) is None


def tick():
    """From the schedule. Goes on with a change of the main key that stopped, and encrypts what is left from before."""
    here = place()
    if not here:
        return
    try:
        if load("next"):
            with alone():
                if load("next"):
                    finish(folder(),here)
        with alone():
            for half in folder().glob(HALF+"*"):
                half.unlink(missing_ok=True)
        if time.monotonic()-started > SETTLED or all(encrypted(p) for p in files(folder())):
            seal()
    except (OSError,ValueError) as exc:
        log.error("Private files not encrypted: %s",type(exc).__name__)
