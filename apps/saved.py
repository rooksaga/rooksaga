"""Private file with the connections of one app. Each has an alias that always stands for the same system."""
import hashlib
import json
import os
from pathlib import Path
import tempfile


class Saved:
    def __init__(self, app, folder):
        self.app, self.folder = app, folder

    def key_path(self):
        binding=[self.app,os.environ["APP_STORE_TENANT"],os.environ["APP_STORE_ADMIN"]]
        return Path(os.getenv(self.folder,"/var/lib/muninn-private")) / hashlib.sha256(json.dumps(binding).encode()).hexdigest()

    def ready(self):
        return bool(os.getenv("APP_STORE_TENANT") and os.getenv("APP_STORE_ADMIN") and self.key_path().is_file())

    def connections(self):
        """Every saved connection by its alias. A file from before several were possible holds just one."""
        if not self.ready():
            return {}
        saved=json.loads(self.key_path().read_text())
        rows=saved["connections"] if "connections" in saved else [saved]
        return {row["cluster"]:row for row in rows}

    def config(self, alias=""):
        saved=self.connections()
        if not alias and len(saved)==1:
            return next(iter(saved.values()))
        if alias not in saved:
            raise ValueError()
        return saved[alias]

    def conflict(self, settings, replace):
        """Why this cannot be saved. One alias must always stand for one system, and one system for one alias."""
        saved=self.connections()
        alias=settings["cluster"]
        if replace and alias not in saved:
            return "This connection no longer exists. Refresh the App Store."
        if not replace and alias in saved:
            return "This alias is already in use. Choose another one, or select the connection to replace its details."
        if any(row["endpoint"].casefold()==settings["endpoint"].casefold() for key,row in saved.items() if key!=alias):
            return "This address is already connected under another alias."

    def save_key(self, settings):
        self.store({**self.connections(),settings["cluster"]:settings})

    def pause(self, alias, paused):
        saved=self.connections()
        saved[alias]["paused"]=paused
        self.store(saved)

    def forget(self, alias):
        """Returns whether any connection is left."""
        saved=self.connections()
        del saved[alias]
        if saved:
            self.store(saved)
        else:
            self.key_path().unlink()
        return bool(saved)

    def store(self, saved):
        path=self.key_path()
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,mode="w") as f:
            json.dump({"connections":list(saved.values())},f)
        os.replace(f.name,path)

    def test(self, discover):
        import httpx
        results,failed=[],0
        for alias,saved in self.connections().items():
            if saved.get("paused"):
                results.append(f"{alias}: paused")
                continue
            try:
                results.append(f"{alias}: {len(discover(saved)[0])} resources")
            except (httpx.HTTPError,OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError):
                failed+=1
                results.append(f"{alias}: cannot be read, check network, certificate and token")
        if failed and failed==len(results):
            raise ValueError()
        return ". ".join(results)+". Check expected visibility in Discovery."
