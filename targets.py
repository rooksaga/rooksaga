"""Where the automatic backup goes: an SMB share or an NFS share.

The application speaks SMB and NFS itself, so it needs no right to mount anything. Each kind can do the same five things: put a
file, list, read, remove, and say how much space is left. A file is written under another name first and gets its own name when
it is complete, so half a file is never taken for a backup. What goes wrong is said in one sentence that a person can act on."""
import ctypes
import ctypes.util
import errno
import os
import re
import secrets
import stat as modes

PART, PIECE = ".part", 256*1024
NAME = re.compile(r"rooksaga-[A-Za-z0-9._-]{1,150}|\.rooksaga-[a-z0-9-]{1,60}")


class Trouble(ValueError):
    """Said to a person as it stands. It never holds a password."""


def plain(name):
    if not NAME.fullmatch(name.removesuffix(PART)):
        raise Trouble("Rooksaga touches only files that it made itself.")
    return name


def parts(path):
    """A folder inside the share, in pieces. Nothing leads out of it."""
    found = [p for p in re.split(r"[\\/]+",path or "") if p]
    if any(p in (".","..") or re.search(r'[\x00-\x1f:*?"<>|]',p) for p in found):
        raise Trouble("Enter the folder as a plain path, for example backups/rooksaga.")
    return found


def host(name):
    if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?|[0-9a-fA-F:]{2,39}",name or ""):
        raise Trouble("Enter the name or the address of the server only, for example storage.example.org.")
    return name


TWICE = "A file with this name is there already. Rooksaga never replaces a backup."
FULL = "The target is full. Make space there, or keep fewer backups."


class Smb:
    def __init__(self, t):
        self.server, self.t = host(t.get("server")), t
        share = parts(t.get("share"))
        if len(share) != 1:
            raise Trouble("Enter the name of the share only. A folder inside it has a field of its own.")
        self.at, self.known = "\\\\"+"\\".join([self.server,*share,*parts(t.get("folder"))]), {}

    def __enter__(self):
        import smbclient
        self.smb = smbclient
        smbclient.register_session(self.server,username=self.t.get("account"),password=self.t.get("password"),connection_timeout=10,connection_cache=self.known,require_signing=True)
        return self

    def __exit__(self, *_):
        try:
            self.smb.reset_connection_cache(fail_on_error=False,connection_cache=self.known)
        except Exception:
            pass

    def said(self, e):
        text = f"{type(e).__name__} {e}".lower()
        for words, says in ((("logon_failure","0xc000006d","spnego","authentication"),"The server does not accept this account or password."),
                            (("account_locked","0xc0000234","account_disabled","0xc0000072","password_expired","0xc0000071"),"The server knows this account but has locked it, or its password is too old."),
                            (("bad_network_name","0xc00000cc","0xc0000225"),"The server answers, but it has no share with this name."),
                            (("path_not_found","0xc000003a","name_not_found","0xc0000034","no such file"),"The share has no such folder. Create it there first."),
                            (("disk_full","0xc000007f","quota"),FULL),(("access_denied","0xc0000022","permission"),"This account may not write into this folder.")):
            if any(w in text for w in words):
                return says
        if any(w in text for w in ("failed to connect","timed out","timeout","refused","unreachable","not known","resolve")):
            return "The server does not answer on port 445. Look at its name, and whether SMB is on and the firewall lets Rooksaga through."
        return "SMB says something that Rooksaga does not know ("+type(e).__name__+")."

    def path(self, name):
        return self.at+"\\"+name

    def open(self, name, new):
        return self.smb.open_file(self.path(name),mode="xb" if new else "rb",connection_cache=self.known)

    def rename(self, a, b):
        self.smb.replace(self.path(a),self.path(b),connection_cache=self.known)

    def unlink(self, name):
        self.smb.remove(self.path(name),connection_cache=self.known)

    def names(self):
        return {e.name:e.stat().st_size for e in self.smb.scandir(self.at,connection_cache=self.known) if e.is_file()}

    def space(self):
        return self.smb.stat_volume(self.at,connection_cache=self.known).caller_available_size


class Statvfs(ctypes.Structure):
    _fields_ = [(n,ctypes.c_uint64) for n in ("bsize","frsize","blocks","bfree","bavail","files","ffree","favail","fsid","flag","namemax")]


class Stat64(ctypes.Structure):
    _fields_ = [(n,ctypes.c_uint64) for n in ("dev","ino","mode","nlink","uid","gid","rdev","size","blksize","blocks","atime","mtime","ctime","atime_nsec","mtime_nsec","ctime_nsec","used")]


class Dirent(ctypes.Structure):
    """The first fields of an entry in libnfs 5. The others are not read."""


Dirent._fields_ = [("next",ctypes.POINTER(Dirent)),("name",ctypes.c_char_p)]


class NfsFile:
    def __init__(self, nfs, handle):
        self.nfs, self.handle = nfs, handle

    def __enter__(self):
        return self

    def __exit__(self, *_):
        handle, self.handle = self.handle, None
        if handle:
            self.nfs.ask("close",handle)

    def write(self, piece):
        done = 0
        while done < len(piece):
            rest = piece[done:]
            done += self.nfs.ask("write",self.handle,ctypes.c_uint64(len(rest)),rest)

    def read(self, count):
        held = ctypes.create_string_buffer(count)
        got = self.nfs.ask("read",self.handle,ctypes.c_uint64(count),held)
        return held.raw[:got]


class Nfs:
    """NFS version 3 through libnfs, which comes with the image."""
    def __init__(self, t):
        self.server, self.export = host(t.get("server")), "/"+"/".join(parts(t.get("share")))
        self.at = "/"+"/".join(parts(t.get("folder")))

    def __enter__(self):
        found = ctypes.util.find_library("nfs") or "libnfs.so.14"
        try:
            self.lib = ctypes.CDLL(found)
        except OSError:
            raise Trouble("This image of Rooksaga has no NFS.") from None
        for name in ("init_context","get_error","readdir"):
            getattr(self.lib,"nfs_"+name).restype = ctypes.POINTER(Dirent) if name == "readdir" else ctypes.c_char_p if name == "get_error" else ctypes.c_void_p
        self.context = ctypes.c_void_p(self.lib.nfs_init_context())
        self.lib.nfs_set_timeout(self.context,15000)
        try:
            self.ask("mount",self.server.encode(),self.export.encode())
        except OSError:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        if self.context:
            self.lib.nfs_destroy_context(self.context)
        self.context = None

    def ask(self, what, *values):
        answer = getattr(self.lib,"nfs_"+what)(self.context,*values)
        if answer < 0:
            text = (self.lib.nfs_get_error(self.context) or b"").decode(errors="replace")
            raise OSError(-answer,what+" "+text)
        return answer

    def said(self, e):
        text = str(e).lower()
        if "failed to start connection" in text:
            return "The name of the server is not known here. Look at how it is written, or enter its address."
        if "mount" in text and (e.errno in (errno.EACCES,errno.EPERM) or "access denied" in text or "acces" in text):
            return ("The NFS server does not let Rooksaga in, or it has no such path. Allow the address of the Rooksaga server for this path. Many servers also ask for a privileged port. "
                    "Rooksaga has none, so allow non-privileged ports there. The option is often called “insecure”.")
        if "mount" in text and (e.errno == errno.ENOENT or "noent" in text):
            return "The server answers, but it does not export this path."
        if e.errno in (errno.ENOSPC,errno.EDQUOT):
            return FULL
        if e.errno in (errno.EACCES,errno.EPERM,errno.EROFS):
            return "Rooksaga may not write into this folder. NFS goes by user numbers, and Rooksaga comes as 10001 or as the number to which the server maps it."
        if e.errno == errno.ENOENT:
            return "The exported path has no such folder. Create it there first."
        return "The server does not answer. Look at its name, and whether NFS version 3 is on and the firewall lets Rooksaga through."

    def path(self, name):
        return (self.at.rstrip("/")+"/"+name).encode()

    def open(self, name, new):
        handle = ctypes.c_void_p()
        if new:
            self.ask("open2",self.path(name),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600,ctypes.byref(handle))
        else:
            self.ask("open",self.path(name),os.O_RDONLY,ctypes.byref(handle))
        return NfsFile(self,handle)

    def rename(self, a, b):
        self.ask("rename",self.path(a),self.path(b))

    def unlink(self, name):
        self.ask("unlink",self.path(name))

    def names(self):
        handle, found = ctypes.c_void_p(), {}
        self.ask("opendir",self.at.encode(),ctypes.byref(handle))
        try:
            while entry := self.lib.nfs_readdir(self.context,handle):
                name = entry.contents.name.decode(errors="replace")
                if NAME.fullmatch(name.removesuffix(PART)):
                    s = Stat64()
                    self.ask("lstat64",self.path(name),ctypes.byref(s))
                    if modes.S_ISREG(s.mode):
                        found[name] = s.size
        finally:
            self.lib.nfs_closedir(self.context,handle)
        return found

    def space(self):
        s = Statvfs()
        self.ask("statvfs64",self.at.encode(),ctypes.byref(s))
        return s.bavail*s.frsize


KINDS = {"smb":Smb,"nfs":Nfs}


class Target:
    """What the rest of Rooksaga uses. Only names that Rooksaga makes, and only sentences for people come out."""
    def __init__(self, settings):
        self.of = KINDS[settings["kind"]](settings)

    def _try(self, do):
        try:
            return do()
        except Trouble:
            raise
        except Exception as e:
            raise Trouble(self.of.said(e)) from None

    def __enter__(self):
        self._try(self.of.__enter__)
        return self

    def __exit__(self, *_):
        self.of.__exit__()

    def put(self, name, pieces):
        """Everything or nothing. What stops in the middle is taken away again."""
        plain(name)
        if name in self.names():
            raise Trouble(TWICE)
        ours = []

        def given():
            """What fails while the backup is made is not the fault of the target."""
            try:
                yield from pieces
            except GeneratorExit:
                # The target stopped, and nobody wants the rest. That is no fault of the backup.
                raise
            except BaseException as e:
                ours.append(e)
                raise

        def write():
            with self.of.open(name+PART,True) as f:
                for piece in given():
                    f.write(piece)
                    self.size += len(piece)
            self.of.rename(name+PART,name)
        self.size = 0
        try:
            self._try(write)
        except BaseException:
            try:
                self.of.unlink(name+PART)
            except Exception:
                pass
            if ours:
                raise ours[0] from None
            raise
        return self.size

    def read(self, name):
        with self._try(lambda:self.of.open(plain(name),False)) as f:
            while piece := self._try(lambda:f.read(PIECE)):
                yield piece

    def remove(self, name):
        self._try(lambda:self.of.unlink(plain(name)))

    def names(self):
        return {n:s for n,s in self._try(self.of.names).items() if NAME.fullmatch(n.removesuffix(PART))}

    def space(self):
        return self._try(self.of.space)

    def test(self):
        """Writes, reads back, compares and removes. Returns the free space, or 0 if the server does not say it."""
        name, sent = ".rooksaga-test-"+secrets.token_hex(4), secrets.token_bytes(300000)
        self.put(name,[sent[:PIECE],sent[PIECE:]])
        try:
            if b"".join(self.read(name)) != sent:
                raise Trouble("The file came back changed. Do not use this target.")
        finally:
            self.remove(name)
        return self.space()
