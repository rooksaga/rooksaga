"""Where an item is in its life, what it is used for, and how much care follows from both.

This says what should be. What is happening right now comes from the tools that know, and is not stored."""
from datetime import date, timedelta

from model.validate import CATALOG

STATES = CATALOG["states"]
USES = CATALOG["uses"]
OPEN = tuple(STATES)
# Nothing may rest forever without anybody looking again.
DATED = ("phasing-out", "dormant", "archived")
LONGEST = timedelta(days=3*366)
PARTS = {"runs": "Runs", "updates": "Updates", "monitored": "Monitoring", "backup": "Backup"}
# What holds data that can be lost: machines, storage and software. A cable, a camera or a part inside of a machine holds none.
HOLDS, EMPTY = {"Compute","Software","Data set"}, {"Connected device","Hardware component"}
CHANGEABLE = ("updates", "monitored", "backup")
WORDS = {"yes": "Yes", "no": "No", "optional": "Not needed", "may": "May run", "interrupted": "Interrupted",
         "progress": "In progress", "muted": "Muted", "security": "Security updates only", "copy": "The copy only"}


def state_of(item):
    """The lifecycle, which a person chose. What the clock says stands beside it, see planned.should."""
    state = item.get("life",{}).get("state","active")
    # Maintenance was a state of the lifecycle in the first builds.
    return "active" if state == "maintenance" else state


def holds(lineage):
    """Whether this class usually holds data. A person can still say that a copy is needed, or not."""
    kinds = set(lineage)
    return bool(kinds & HOLDS) and not kinds & EMPTY


def usual(state, use, unique, works=False, data=True):
    """An item without a stated use counts as production, so a forgotten field hides no problem."""
    important = use in ("", "production")
    copy = "yes" if important and data or unique else "optional"
    if state == "planned":
        return dict(runs="may", updates="optional", monitored="optional", backup="yes" if unique else "optional")
    if works and state in ("active", "phasing-out"):
        return dict(runs="interrupted", updates="progress", monitored="muted", backup=copy)
    if state == "dormant":
        return dict(runs="no", updates="no", monitored="no", backup=copy)
    if state == "phasing-out":
        return dict(runs="yes", updates="security", monitored="yes" if important else "optional", backup=copy)
    if state == "archived":
        return dict(runs="no", updates="no", monitored="copy", backup="yes")
    if state == "retired":
        return dict(runs="no", updates="no", monitored="no", backup="no")
    return dict(runs="yes", updates="yes", monitored="yes" if important else "optional", backup=copy)


def plan(item, irreplaceable=False, data=True):
    """irreplaceable: a person said that something would be lost which nobody can make again. data: see holds()."""
    care = item.get("care", {})
    normal = usual(state_of(item), care.get("use", ""), care.get("unique", False) or irreplaceable, bool(item.get("window")),data)
    result = []
    for part,value in normal.items():
        own = care.get("exceptions", {}).get(part)
        result.append(dict(part=part, label=PARTS[part], value=own["value"] if own else value, usual=value,
                           reason=own["reason"] if own else ""))
    return result


def check_life(state, until, party, today, entries):
    """The stored part of a state besides its reason. Raises ValueError with a message for the person."""
    if state not in DATED:
        if until or party:
            raise ValueError("This state has no date and no responsible person.")
        return {}
    try:
        day = date.fromisoformat(until)
    except ValueError:
        raise ValueError("Choose a date to look again.") from None
    if not today < day <= today+LONGEST:
        raise ValueError("Choose a date to look again within the next three years.")
    if not entries.get(party, {}).get("active"):
        raise ValueError("Choose the person or group that looks again.")
    return dict(until=day.isoformat(), party=party)


def check_care(care):
    if care.use and care.use not in USES:
        raise ValueError("Choose a use from the list.")
    exceptions = {}
    for part,own in care.exceptions.items():
        if part not in CHANGEABLE or own.value not in ("yes", "no"):
            raise ValueError("Only updates, monitoring and backup can differ from the usual plan.")
        if not own.reason.strip():
            raise ValueError(f"Say why {PARTS[part].lower()} is different here.")
        exceptions[part] = dict(value=own.value, reason=own.reason.strip())
    return dict(use=care.use, unique=care.unique, exceptions=exceptions)
