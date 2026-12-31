"""Reviewed first-party packages shipped with this build only."""
from attributes import icon_problems, problems

from . import mcp, openrouter, node64, proxmox, ansible, unifi, endoflife, publicnames, appversions, devicecatalogue, loki, proxmoxbackup, snmp, uptimekuma, pihole, adguard, npm, traefik, authentik, zohomail


# What every app has, and what a capability promises on top. apps/README.md has the same table. A capability without a function has none to call.
EVERY = ("ready","test_connection")
NEEDS = {"inventory.read":("discover",), "discovery.read":("discover",), "health.read":("live",), "node.status":(), "logs.read":("hosts","match","lines","live"),
         "containers.read":("containers",), "copies.read":("copies",), "jobs.read":("jobs",), "runs.read":("runs",), "signins.read":("signins",), "accounts.read":("accounts",),
         "groups.read":("entitled",), "subscription.read":("subscription",), "text.generate":("generate",), "agents.read":(), "dates.read":("products","versions"),
         "names.read":("look",), "versions.read":("look",), "models.read":("names",), "repository.read":("inspect_repository",)}


def missing(package):
    """A sentence for each function that an app has to have and has not, and for a capability that nobody knows."""
    promised = [(name,"every app needs") for name in EVERY]+[(name,f"its capability {c} promises") for c in package.manifest["capabilities"] for name in NEEDS.get(c,())]
    return [f"The capability {c} is not known" for c in package.manifest["capabilities"] if c not in NEEDS]+[
        f"It has no function {name}, which {why}" for name,why in promised if not callable(getattr(package,name,None))]


def official_registry():
    registry = {}
    for package in (openrouter, node64, uptimekuma, pihole, adguard, npm, traefik, proxmox, proxmoxbackup, unifi, snmp, ansible, loki, authentik, zohomail, endoflife, publicnames, appversions, devicecatalogue, mcp):
        meta = package.manifest
        key = meta["id"]
        if (key in registry or key in {"basic", "oidc"} or
                meta["api_version"] != 1 or meta["publisher"] != "Rooksaga" or
                key != package.__name__.split(".")[-1]):
            raise RuntimeError("Invalid official app registration")
        wrong = problems(meta)+icon_problems(meta)+missing(package)
        if wrong:
            raise RuntimeError(f"App {key} does not follow the rules. " + ". ".join(wrong))
        registry[key] = package
    return registry
