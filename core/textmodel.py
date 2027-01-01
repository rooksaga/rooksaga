"""The language model that an administrator connected. Everything else asks here and never names the app that brings it.

An app offers it with "text.generate" in its manifest. Today there is one."""
from core.appstate import REGISTRY, current


def app():
    """The module of the one app whose manifest offers text.generate. Callers go through this module, so a check can replace its functions."""
    return next(package for package in REGISTRY.values() if "text.generate" in package.manifest["capabilities"])


def key():
    """The id of that app, which the records about it carry."""
    return app().manifest["id"]


def name():
    """What people call it. They have to know who reads what they send."""
    return app().manifest["name"]


def ready(db, tenant):
    """The saved state of the app when an administrator enabled it and its key is there, otherwise None."""
    state = current(db, tenant, key())
    return state if state["enabled"] and app().ready() else None


def generate(settings, prompt, *, meter, **limits):
    """Asks the model for a text. The limits are the ones the app takes."""
    return app().generate(settings, prompt, meter=meter, **limits)


def balance():
    """What the provider says is left on the account, as the app reads it."""
    return app().balance()


BudgetExhausted = app().BudgetExhausted
