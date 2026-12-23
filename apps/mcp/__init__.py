"""The switch for agent access. The endpoint is mcp_server.py, the access rules are in agents.py."""
import json
from pathlib import Path

manifest = json.loads((Path(__file__).parent / "manifest.json").read_text())


def ready():
    return True


def test_connection(settings):
    return "Agent access is part of this application. Give out access under Settings, Agents, and connect a client."
