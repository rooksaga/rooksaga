"""Private file with the connections of one app. Each has an alias that always stands for the same system."""
import hashlib
import json
import os
from pathlib import Path

from apps.kit import vault


class Told(ValueError):
    """A sentence for a person, written in the app. It holds no address, no name and no answer of the source."""


class Closed(Told):
    """The source answers, but it may not show this part. Everything else goes on."""


class Saved:
    def __init__(self, app, folder):
        self.app, self.folder = app, folder

    def key_path(self):
        binding=[self.app,os.environ["APP_STORE_TENANT"],os.environ["APP_STORE_ADMIN"]]
        return Path(os.getenv(self.folder,"/var/lib/muninn-private")) / hashlib.sha256(json.dumps(binding).encode()).hexdigest()

    def ready(self):
        return bool(os.getenv("APP_STORE_TENANT") and os.getenv("APP_STORE_ADMIN") and vault.text(self.key_path()) is not None)

    def connections(self):
        """Every saved connection by its alias. A file from before several were possible holds just one."""
        if not (os.getenv("APP_STORE_TENANT") and os.getenv("APP_STORE_ADMIN")):
            return {}
        try:
            saved=json.loads(vault.read(self.key_path()))
        except (FileNotFoundError,vault.Locked):
            return {}
        rows=saved["connections"] if "connections" in saved else [saved]
        return {row["cluster"]:vault.hide(row) for row in rows}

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
            vault.remove(self.key_path())
        return bool(saved)

    def store(self, saved):
        vault.write(self.key_path(),json.dumps({"connections":list(saved.values())}))

    def test(self, discover):
        import httpx
        results,failed=[],0
        for alias,saved in self.connections().items():
            if saved.get("paused"):
                results.append(f"{alias}: paused")
                continue
            try:
                results.append(f"{alias}: {len(discover(saved)[0])} resources")
            except Told as exc:
                failed+=1
                results.append(f"{alias}: {exc}")
            except (httpx.HTTPError,OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError):
                failed+=1
                results.append(f"{alias}: cannot be read, check network, certificate and token")
        if failed and failed==len(results):
            raise ValueError()
        return ". ".join(results)+". Check expected visibility in Discovery."
