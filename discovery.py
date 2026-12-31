"""The words for the sources of Node64 on the page of an item and in the ranking of sources. digest is offered from here to the rest of the core."""
from apps import node64
from apps.kit import digest
from model.validate import CATALOG

RULES = node64.manifest["discovery"]
DEFAULTS = {k: CATALOG["classes"][rule["class"]]["label"] for k, rule in RULES.items()}
FEEDS = {k:"Node64 / " + rule["feed"] for k, rule in RULES.items()}
