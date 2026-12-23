"""Was an idea checked before it is built? See IDEAS.md. This looks whether the answers are there and whether the points can be
tested. It cannot judge whether an answer is right, and it never closes or changes a story."""
import json
import os
import re
import subprocess
import sys

LINES = ("Vision","Model","Architecture","Design","Rights","Simpler")
ANSWERS = ("fits","changes","conflicts","not touched")
MARKS = ("ready","needs check","needs decision")
# Words that nobody can answer with yes or no, unless a number stands beside them.
VAGUE = re.compile(r"(?i)\b(fast|quick(?:ly)?|slow|easy|easily|simple|simply|intuitive|user.friendly|nice|good|well|better|modern|clean|robust|scalable|appropriate(?:ly)?|properly|correctly|as expected|if possible|etc)\b")
NEVER = re.compile(r"(?i)\b(never|no|not|nobody|nothing|none|cannot|refuse[sd]?|without|only)\b")
HIDDEN = re.compile(r"<!--.*?-->",re.S)


def part(body, title):
    found = re.search(r"(?ims)^#{2,3}\s*"+re.escape(title)+r"\s*$(.*?)(?=^#{1,3}\s|\Z)",body)
    return found[1] if found else None


def story(body):
    """What is missing, and what conflicts. Both empty: it can be built."""
    body, missing, conflicts = HIDDEN.sub("",(body or "").replace("\r","")), [], []
    checked = part(body,"Checked against")
    if checked is None:
        missing.append("The part “Checked against” is missing.")
    else:
        for line in LINES:
            found = re.search(r"(?im)^\s*[-*]?\s*\**"+line+r"\**\s*:\**\s*(.*)$",checked)
            said = found[1].strip(" *") if found else ""
            answer = next((a for a in ANSWERS if re.match(re.escape(a)+r"\b",said,re.I)),None)
            if not said:
                missing.append(f"{line} has no answer.")
            elif not answer:
                missing.append(f"{line} begins with one of: {', '.join(ANSWERS)}.")
            elif len(re.sub(r"\W","",said[len(answer):])) < 12:
                missing.append(f"{line} needs a reason.")
            elif answer == "conflicts":
                conflicts.append(line)
    done = part(body,"Done when")
    points = [p.strip() for p in re.findall(r"(?m)^\s*[-*]\s*\[[ xX]\]\s*(.*)$",done or "") if p.strip()]
    if len(points) < 2:
        missing.append("“Done when” needs at least two points that can be answered with yes or no.")
    for p in points:
        vague = VAGUE.search(p)
        if len(p) < 25:
            missing.append(f"This point is too short to be tested: “{p[:60]}”.")
        elif vague and not re.search(r"\d",p):
            missing.append(f"“{vague[0]}” cannot be tested. Say it with a number or an example: “{p[:60]}…”.")
    if points and not any(NEVER.search(p) for p in points):
        missing.append("No point says what must not happen.")
    return missing, conflicts


# What belongs to the architecture: a table, a way in, a service, something we depend on.
SHAPES = ((r"^\d{3}\.sql$","a table"),(r"^(?:Dockerfile|compose[\w.]*\.ya?ml|requirements[\w.]*)$","a service or a dependency"),(r"^apps/[^/]+/__init__\.py$","an app"))


def change(body, added, touched, ways=()):
    """A pull request names its story, and says what it does to the architecture if it adds something of weight."""
    body, missing = HIDDEN.sub("",body or ""), []
    if not re.search(r"(?i)#\d+|\bno story\b",body):
        missing.append("Name the story, such as “Story: #12”, or write “No story” and why, for a small repair.")
    weight = sorted({what for f in added for shape,what in SHAPES if re.search(shape,f)} | ({"a way in without sign-in"} if ways else set()))
    said = re.search(r"(?im)^\s*\**Architecture\**\s*:\**\s*(.+)$",body)
    if weight and "ARCHITECTURE.md" not in touched and not (said and len(re.sub(r"\W","",said[1])) >= 25):
        missing.append(f"This adds {' and '.join(weight)}. Change ARCHITECTURE.md, or say in a line “Architecture: …” why it stays true.")
    return missing


def gh(*words):
    return subprocess.run(["gh",*words],check=True,capture_output=True,text=True).stdout


NOTE = "<!-- story check -->"


def mark(repo, event):
    """Sets one of three labels and keeps one comment up to date. Text of an issue is only read, never run."""
    issue = event["issue"]
    if "pull_request" in issue or not issue["title"].startswith("Story:"):
        return
    number, missing, conflicts = str(issue["number"]), *story(issue["body"])
    wanted = "needs check" if missing else "needs decision" if conflicts else "ready"
    have = {l["name"] for l in issue["labels"]}
    if wanted not in have or have & set(MARKS)-{wanted}:
        gh("issue","edit",number,"--repo",repo,"--add-label",wanted,*[x for l in sorted(have & set(MARKS)-{wanted}) for x in ("--remove-label",l)])
    text = NOTE+"\n"+("Before this is built, something is missing. See IDEAS.md.\n\n"+"\n".join("- "+m for m in missing) if missing else
                      f"The check says that this conflicts with: {', '.join(conflicts)}. The maintainer decides." if conflicts else "Checked. This can be built.")
    old = [c for c in json.loads(gh("api",f"repos/{repo}/issues/{number}/comments","--paginate")) if c["body"].startswith(NOTE)]
    if old and old[-1]["body"] != text:
        gh("api","-X","PATCH",f"repos/{repo}/issues/comments/{old[-1]['id']}","-f","body="+text)
    elif not old and wanted != "ready":
        gh("issue","comment",number,"--repo",repo,"--body",text)
    print(wanted,*missing,sep="\n- ")


def pull(event):
    base = event["pull_request"]["base"]["sha"]
    git = lambda *a:subprocess.run(["git",*a],check=True,capture_output=True,text=True).stdout
    added, touched = git("diff","--name-only","--diff-filter=A",base+"...HEAD").split(), git("diff","--name-only",base+"...HEAD").split()
    ways = re.findall(r"(?m)^\+OPEN = ",git("diff",base+"...HEAD","--","check_access.py"))
    missing = change(event["pull_request"]["body"],added,touched,ways)
    print("\n".join(missing) or "The pull request names its story and its architecture.")
    return bool(missing)


if __name__ == "__main__":
    with open(os.environ["GITHUB_EVENT_PATH"]) as f:
        what = json.load(f)
    if "pull_request" in what:
        sys.exit(pull(what))
    mark(os.environ["GITHUB_REPOSITORY"],what)
