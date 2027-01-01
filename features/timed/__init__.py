"""What Rooksaga does by itself and what keeps failing there, as one task for the administrators.

However many fail, they mostly have one reason, so it is one task. core/schedule.py knows what fails, and only as long as the program runs."""
from core import clock, schedule
from apps.kit import digest


def waiting(db, tenant, state):
    rows = schedule.stuck()
    if not rows:
        return
    name, _, kind = rows[0]
    if len(rows) > 1:
        title = f"{len(rows)} things that run by themselves do not work"
        ask = ", ".join(f"{name} ({kind or 'does not end'})" for name,_,kind in rows)+". Rooksaga goes on trying."
    elif kind:
        title, ask = f"“{name}” does not work", f"Every try for more than an hour ended with {kind}. Rooksaga goes on trying, and the rest works."
    else:
        title, ask = f"“{name}” does not end", "It began more than an hour ago, and everything after it waits. Restart Rooksaga."
    yield dict(key="timed:stuck",version=digest([(name,since.isoformat()) for name,since,_ in rows]),title=title,ask=ask,count=len(rows),
               since=clock.day_of(min(since for _,since,_ in rows)),why="Only an administrator looks after the server",
               priority="Normal",administrators=True,full=True)
