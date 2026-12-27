"""Reviewed first-party packages shipped with this build only."""
from attributes import icon_problems, problems

from . import mcp, openrouter, node64, proxmox, ansible, unifi, endoflife, publicnames, appversions, devicecatalogue, loki, proxmoxbackup, snmp, uptimekuma, pihole, adguard, npm, traefik, authentik, zohomail


def official_registry():
    registry = {}
    for package in (openrouter, node64, uptimekuma, pihole, adguard, npm, traefik, proxmox, proxmoxbackup, unifi, snmp, ansible, loki, authentik, zohomail, endoflife, publicnames, appversions, devicecatalogue, mcp):
        meta = package.manifest
        key = meta["id"]
        if (key in registry or key in {"basic", "oidc"} or
                meta["api_version"] != 1 or meta["publisher"] != "Rooksaga" or
                key != package.__name__.split(".")[-1]):
            raise RuntimeError("Invalid official app registration")
        wrong = problems(meta)+icon_problems(meta)
        if wrong:
            raise RuntimeError(f"App {key} does not follow the rules. " + ". ".join(wrong))
        registry[key] = package
    return registry
