"""The first question of the first page: what does this person need? Articles for a whole sentence, names that stand in it, and
whether the services of the person work. Nothing is stored and no language model is asked."""
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse

MOST = 5


def need(db, user, text):
    from agent_read import lineage, published
    from articles import directory
    from find import find
    from incidents import Desk, suggested
    from integrations import manager
    from inventory import unused
    from reading import EMPTY, search, words
    desk, asked = Desk(db,user.tenant,user), set(words(text))
    rows = {str(r["article"]):r for r in published(db,user.tenant)}
    helps = [dict(id=str(r["article"]),name=r["title"],about="Article"+(" · needs a check" if r["expired"] or r["overdue"] else "")) for r in search(rows,text)[:MOST]]
    # A name counts if all of it stands in the sentence. What was typed as a name is found as in the menu.
    inside = lambda name:bool(own := set(words(name))-EMPTY) and own <= asked
    items, service = desk.state["item"], suggested(desk,text)
    row = lambda k:dict(id=k,name=items[k]["name"],about=lineage(desk.state,items[k]["category"])[0],service=desk.is_service(k))
    exact = find(db,user.tenant,text,manager(user))
    keys = list(dict.fromkeys([*([service] if service else []),*sorted(k for k,i in items.items() if inside(i["name"]) and not unused(desk.state,k)),*(r["id"] for r in exact["items"]["rows"])]))
    people = [dict(id=k,name=e["name"],about="Group" if e["kind"] == "group" else "User") for k,e in directory(db,user.tenant).items() if e["active"] and inside(e["name"])]
    people += [r for r in exact["people"]["rows"] if r["id"] not in {p["id"] for p in people}]
    return dict(helps=helps,items=[row(k) for k in keys[:MOST]],people=people[:MOST],service=row(service) if service else None)


def services(db, user):
    """What this person may use. If nobody wrote that down, all business services. How they are is asked separately, because tools need time."""
    import planned
    from entitled import Who
    from incidents import Desk, read
    from inventory import unused
    desk = Desk(db,user.tenant,user)
    every = [k for k in desk.state["item"] if desk.is_service(k) and not unused(desk.state,k)]
    mine = Who(db,user.tenant,desk.state).mine(db,user) & set(every)
    meant, reports, rows = planned.should(desk.state), read(db,user.tenant), []
    for k in sorted(mine or every,key=lambda k:desk.state["item"][k]["name"].casefold()):
        known = desk.same(reports,service=k)
        rows.append(dict(id=k,name=desk.state["item"][k]["name"],since=min((r["since"] for r in known),default=None),works=bool(known) and all(r["works"] for r in known),
                         # Who may not read a report learns only that there is one.
                         report=next((str(r["id"]) for r in known if desk.sees(r)),None),
                         now=meant[k]["says"] if k in meant and meant[k]["state"] != "running" else ""))
    return dict(mine=bool(mine),rows=rows)


def register_need(app, identity, connect):
    from auth import role

    def member(user=Depends(identity)):
        if role(user) not in ("administrator","editor","reviewer","reader"):
            raise HTTPException(403,"Sign in with a role to use this.")
        return user

    @app.get("/need.js")
    def script(user=Depends(identity)):
        return FileResponse("need.js",media_type="text/javascript")

    @app.get("/need")
    def asked(text:str="",user=Depends(member)):
        if not text.strip() or len(text) > 200:
            raise HTTPException(422,"Type up to 200 characters.")
        with connect() as db:
            return need(db,user,text)

    @app.get("/need/services")
    def used(user=Depends(member)):
        with connect() as db:
            return services(db,user)
