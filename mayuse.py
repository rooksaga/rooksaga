"""Who may use a service, as one suggestion of an assistant: everyone, groups that exist, or one new group.

One yes saves all of it with the functions of the pages. A new group is always a team, so it gives nobody a right."""
from uuid import UUID

from pydantic import Field

from core import proposals
from entitled import HERE, MOST, Who, keep
from together import Strict, refuse

KIND = "may-use"


class Group(Strict):
    """A group that does not exist yet."""
    name: str = Field(min_length=1,max_length=120,description="What your person calls it, such as Night team")
    members: list[str] = Field(min_length=1,max_length=50,description="People by their name under Users and groups. Ask if you do not know it")


def pick(entries, kind, listed):
    """An assistant knows names, or the IDs it was given. Nobody is added here."""
    known, found = {k:e["name"] for k,e in entries.items() if e["kind"] == kind and e["active"]}, []
    for one in listed:
        same = [one] if one in known else [k for k,n in known.items() if n.casefold() == one.strip().casefold()]
        if len(same) != 1:
            there = ", ".join(sorted(known.values(),key=str.casefold)[:30]) or "nobody yet"
            refuse(422,f"“{one[:80]}” is "+("the name of several entries. Your person chooses on the page who is meant." if same else
                       f"no active {'person' if kind == 'user' else 'group'} under Users and groups. There: {there}. Ask your person who is meant."))
        found += same
    return list(dict.fromkeys(found))


def package(db, tenant, state, ref, everyone, groups, new, reason):
    who = Who(db,tenant,state)
    if not who.is_service(ref):
        refuse(422,"Use the ID from search, of a business service that is in use.")
    if everyone == bool(groups or new):
        refuse(422,"Name groups or a new group, or say everyone.")
    ids, members = pick(who.entries,"group",groups), pick(who.entries,"user",new.members) if new else []
    if len(ids)+bool(new) > MOST:
        refuse(422,f"At most {MOST} groups.")
    if new and (same := next((e for e in who.entries.values() if e["kind"] == "group" and e["name"].casefold() == new.name.strip().casefold()),None)):
        refuse(422,"There is a group with this name already. "+("If your person means that one, name it in groups." if same["active"] else "It is not active. Take another name."))
    own = who.of(ref)
    said = own["said"] or dict(everyone=False,groups=[])
    if not new and everyone == said["everyone"] and set(ids) == {g["id"] for g in said["groups"]}:
        refuse(422,"This is written down already.")
    return dict(kind=KIND,ref=ref,action="",reason=reason,everyone=everyone,groups=ids,new=dict(name=new.name.strip(),members=members) if new else None,
                names={k:who.entries[k]["name"] for k in (*ids,*members)},answer=own["revision"],before=[HERE] if said["everyone"] else [g["name"] for g in said["groups"]])


def involved(c):
    return [c["ref"]]


def title(state, c):
    return "Who may use "+state["item"][c["ref"]]["name"]


def rows(state, c, responsible=True):
    now = [HERE] if c["everyone"] else [c["names"][g] for g in c["groups"]]+([c["new"]["name"]] if c["new"] else [])
    return [["Who may use it",f"{', '.join(now)} (until now {', '.join(c['before']) or 'nobody wrote it down'})"],
            *([["New group",c["new"]["name"]],["Members",", ".join(c["names"][m] for m in c["new"]["members"])]] if c["new"] else []),
            ["What it changes","It gives nobody access. It shows who may be affected when this stops."]]


def warnings(db, tenant, state, c):
    who = Who(db,tenant,state)
    if not who.is_service(c["ref"]) or (own := who.of(c["ref"]))["revision"] != c["answer"]:
        return ["Somebody changed this since it was suggested. Reject it, and your assistant can suggest it again."]
    return ["The sign-in says already who may use it. Write down only what it does not say."] if own["read"] else []


def long(c):
    return False


def apply(db, user, c, author, account, note):
    """The group first, because the answer names it. Both are saved, or nothing."""
    from core.articles import Entry, edit_entry
    from core.inventory import snapshot
    groups = list(c["groups"])
    if c["new"]:
        entry = Entry(kind="group",name=c["new"]["name"],members=[UUID(m) for m in c["new"]["members"]],purposes=["team"])
        groups.append(str(edit_entry(db,user,entry)["id"]))
    keep(db,user,snapshot(db,user.tenant),c["ref"],c["everyone"],groups,c["answer"])
    return c["ref"], None


def propose(connect, tenant, person, caller, item, everyone, groups, new, reason, evidence):
    """Who may use a service, with a new group if there is none yet."""
    return proposals.propose_pack(connect,tenant,person,caller,reason,evidence,lambda db,state,why:package(db,tenant,state,item,everyone,groups,new,why))
