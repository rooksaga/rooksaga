"""The borders between the parts, as "A small core" in ARCHITECTURE.md describes them. This reads the program and starts nothing.

What crosses a border today stands in borders.json. The list may only get shorter: something new fails here, and so does an
entry that is not needed any more. `python3 test_borders.py` shows the numbers. `python3 test_borders.py write` takes what is
done off the list, and refuses if something new would come on it."""
import ast
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

HERE = Path(__file__).parent
LIST = HERE/"borders.json"
# What an app may use from its own folder of apps, beside its own files.
SHARED = ("kit","saved","web")
FOLDERS = ("core","apps","features")
# What everybody may ask and what asks nobody but each other. Whatever stands here can never be part of a circle.
BOTTOM = {"apps.kit","core","core.attributes","core.clock","core.rights","core.vault","core.week"}


def commands(root=HERE):
    """What a person types or a container starts, such as "python migrate.py". The work is done in the core, in the file with the same name."""
    return {p.stem for p in root.glob("*.py") if f'runpy.run_module("core.{p.stem}",' in p.read_text(encoding="utf-8")}


def files(root=HERE):
    """Every file of the program by its name for an import. No test, no check, and not the model, which stands alone."""
    found, starts = {}, commands(root)
    for path in [*root.glob("*.py"),*(p for folder in FOLDERS for p in root.glob(folder+"/**/*.py"))]:
        if path.name.startswith(("test_","check")) or path.parent == root and path.stem in starts:
            continue
        parts = path.relative_to(root).with_suffix("").parts
        found[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path
    return found


def imported(name, path, tree):
    """What a file imports, and whether it does so while it is loaded."""
    package = name.split(".") if path.name == "__init__.py" else name.split(".")[:-1]
    top = {id(node) for node in tree.body}
    for node in ast.walk(tree):
        if isinstance(node,ast.Import):
            for each in node.names:
                yield each.name, id(node) in top
        elif isinstance(node,ast.ImportFrom):
            base = ".".join([*package[:len(package)-node.level+1],*filter(None,[node.module])]) if node.level else node.module
            for each in node.names:
                yield base+"."+each.name, id(node) in top


def called(word, known):
    """The name of the file that api.py calls so, in the core or beside it."""
    return "core."+word if "core."+word in known else word


def nearest(name, known):
    """The file behind an import. "apps.saved.Told" is something inside of the file "apps.saved"."""
    while name and name not in known:
        name = name.rpartition(".")[0]
    return name


def circle(needs):
    """How many files are in the largest circle, where each one needs all the others in the end."""
    def reach(start, ways):
        seen, wait = {start}, [start]
        while wait:
            for other in ways.get(wait.pop(),()):
                if other not in seen:
                    seen.add(other)
                    wait.append(other)
        return seen
    back = {}
    for one,others in needs.items():
        for other in others:
            back.setdefault(other,set()).add(one)
    left, most = set(needs), 0
    while left:
        one = left.pop()
        same = reach(one,needs) & reach(one,back)
        left -= same
        most = max(most,len(same))
    return most if most > 1 else 0


def names_of_apps(root=HERE):
    """Every word that means one app: word to app. Its id, the name its records carry, and the kinds of its records."""
    found = {}
    for path in sorted(root.glob("apps/*/manifest.json")):
        key, says, program = path.parent.name, json.loads(path.read_text(encoding="utf-8")), path.parent/"__init__.py"
        found[key] = key
        for node in ast.parse(program.read_text(encoding="utf-8")).body if program.is_file() else ():
            if isinstance(node,ast.Assign):
                for target,value in zip(getattr(node.targets[0],"elts",node.targets[:1]),getattr(node.value,"elts",[node.value])):
                    if getattr(target,"id","") == "LABEL" and isinstance(value,ast.Constant) and "." not in value.value:
                        found[value.value] = key
        found |= {kind:key for kind in says.get("discovery",{})}
    return found


# Such a word alone in quotes names an app. “node” or “routes” are ordinary words too: they count where somebody asks for the source.
QUOTED = re.compile(r"""(['"`])([\w .-]+)\1""")
ASKED = re.compile(r"""(?:\bsource|\bprovider|\.id)(?:["']\])?\s*[!=]==?\s*(['"`])([\w .-]+)\1""")
ORDINARY = lambda word:"_" not in word and word.islower()


def apps_named(text, words, ids):
    quoted = {m[2] for m in QUOTED.finditer(text)}
    return {words[w] for w in quoted & words.keys() if w in ids or not ORDINARY(w)} | {words[m[2]] for m in ASKED.finditer(text) if m[2] in words}


def scripts(root=HERE):
    """The pages and what runs in them, without the parts that stand in the folder of an app."""
    return [p for p in [*root.glob("*.js"),*root.glob("*.html"),*root.glob("features/*/page.js")] if ".test." not in p.name]


def measure(root=HERE):
    known = files(root)
    core = [n for n in known if n.startswith("core.")]
    apps = {p.parent.name for p in root.glob("apps/*/manifest.json")}
    meant = names_of_apps(root)
    needs, hidden, says = {}, 0, {}
    for name,path in known.items():
        tree, needs[name] = ast.parse(path.read_text(encoding="utf-8")), set()
        for target,early in imported(name,path,tree):
            other = nearest(target,known)
            if other and other != name:
                needs[name].add(other)
                hidden += not early
        if name.split(".")[0] != "apps":
            says[name] = apps_named(path.read_text(encoding="utf-8"),meant,apps) | apps & {o.split(".")[1] for o in needs[name] if o.startswith("apps.")}
    for path in scripts(root):
        says[path.relative_to(root).as_posix()] = apps_named(path.read_text(encoding="utf-8"),meant,apps)
    part = lambda n:n.split(".")[1] if "." in n else ""
    loose = {n for n in known if "." not in n and n not in FOLDERS}
    return dict(
        loose=sorted(loose),
        core_needs={n:sorted(o for o in needs[n] if o in loose) for n in sorted(core)},
        names_app={n:sorted(v) for n,v in sorted(says.items())},
        app_takes={n:sorted(o for o in needs[n] if not o.startswith("apps") ) for n in sorted(known) if n.startswith("apps.") and part(n) != "kit"},
        names_feature={n:sorted({part(o) for o in needs[n] if o.startswith("features.") and part(o) != part(n)}) for n in sorted(known)},
        circle=circle(needs),
        hidden=hidden)


def tidy(found):
    return {k:{n:v for n,v in rows.items() if v} if isinstance(rows,dict) else rows for k,rows in found.items()}


def said():
    return json.loads(LIST.read_text(encoding="utf-8"))


def declared(root=HERE):
    """What a feature says in its manifest that it needs from other features."""
    return {p.parent.name:set(json.loads(p.read_text(encoding="utf-8")).get("needs",())) for p in root.glob("features/*/manifest.json")}


WAY = dict(
    core_needs="The core does not know a feature. Use an extension point, or give the core what it needs in a core file.",
    names_app="Nobody outside of apps/ names a single app or a kind of its records, also no page. Ask for what an app can do, or let its folder say it.",
    app_takes="An app takes from the core only what apps/kit.py offers.")


def grown(now, old, needs):
    """What is new, as sentences for the person who made it."""
    problems = [f"{n}.py is new beside the core. A new function is a folder in features/, a tool is a folder in apps/." for n in now["loose"] if n not in old["loose"]]
    for kind,way in WAY.items():
        problems += [f"{n if n.endswith(('.js','.html')) else n.replace('.','/')} now has “{o}”. {way}" for n,row in now[kind].items() for o in row if o not in old[kind].get(n,())]
    problems += [f"{n.replace('.','/')} uses the feature “{o}”. "+("Name it under “needs” in the manifest." if n.startswith("features.") else "Only features may use each other.")
                 for n,row in now["names_feature"].items() for o in row if not (n.startswith("features.") and o in needs.get(n.split(".")[1],()))]
    if now["circle"] > old["circle"]:
        problems.append(f"The circle in which each file needs all others grew from {old['circle']} to {now['circle']} files.")
    if now["hidden"] > old["hidden"]:
        problems.append(f"There are {now['hidden']} imports hidden inside of a function, before it were {old['hidden']}. An import stands at the top of a file.")
    return problems


def done(now, old):
    """What stands on the list and is not true any more."""
    return [f"loose: {n}" for n in old["loose"] if n not in now["loose"]]+[f"{kind}: {n} {o}" for kind in WAY for n,row in old[kind].items() for o in row if o not in now[kind].get(n,())]


class Borders(unittest.TestCase):
    def setUp(self):
        self.old = said()
        self.now = tidy(measure())

    def test_nothing_new_crosses_a_border(self):
        if wrong := grown(self.now,self.old,declared()):
            self.fail("\n".join(["",*wrong]))

    def test_the_list_only_holds_what_is_true(self):
        if over := done(self.now,self.old):
            self.fail("\n".join(["","This is done. Run “python3 test_borders.py write” to take it off the list.",*over]))

    def test_the_bottom_asks_nobody(self):
        known = files()
        for name in sorted(BOTTOM):
            others = {nearest(target,known) for target,_ in imported(name,known[name],ast.parse(known[name].read_text(encoding="utf-8")))}
            self.assertEqual(sorted(others-BOTTOM-{""}),[],f"{name} stands at the bottom and needs something above it.")

    def test_the_core_knows_no_kind_of_suggestion(self):
        known, kinds = files(), suggestion_kinds()
        self.assertGreater(len(kinds),4)
        for name in ("proposals","tasks","duties","editing"):
            said = {n.value for n in ast.walk(ast.parse(known["core."+name].read_text(encoding="utf-8"))) if isinstance(n,ast.Constant) and isinstance(n.value,str)}
            self.assertEqual(sorted(said & kinds),[],f"{name}.py names a kind of suggestion. The kind says itself what belongs to it.")

    def test_every_folder_arrives_in_the_image(self):
        """Apps and features are found by their manifest. One that is missing, or kept out of the image, would be gone without a word."""
        allowed = [line[1:] for line in (HERE/".dockerignore").read_text().split() if line.startswith("!")]
        for program in [*HERE.glob("apps/*/__init__.py"),*HERE.glob("features/*/__init__.py")]:
            folder = program.parent.relative_to(HERE)
            self.assertTrue((program.parent/"manifest.json").exists(),f"{folder} has no manifest.json, so nobody finds it.")
            for file in (f.relative_to(HERE) for f in program.parent.iterdir() if f.is_file()):
                self.assertTrue(any(file.match(kind) for kind in allowed),f"{file} never reaches the image. Add its kind to .dockerignore.")

    def test_a_command_only_starts_the_core(self):
        """A file beside the core with the name of one inside would be loaded a second time, with lists and locks of its own."""
        inside, starts = {p.stem for p in HERE.glob("core/*.py")}, commands()
        self.assertGreater(len(starts),5)
        self.assertEqual(sorted(p.name for p in HERE.glob("*.py") if p.stem in inside-starts),[],"Take another name, or start it with runpy.")
        for path in {*HERE.glob("*.py"),*files().values()}:
            used = {target.split(".")[0] for target,_ in imported("",path,ast.parse(path.read_text(encoding="utf-8")))}
            self.assertEqual(sorted(used & inside),[],f"{path.name} asks for these beside the core. They are in it: from core import …")


def suggestion_kinds(root=HERE):
    """The words of the kinds of suggestions that api.py brings to the core."""
    known, kinds = files(root), set()
    for loop in ast.walk(ast.parse(known["api"].read_text(encoding="utf-8"))):
        if isinstance(loop,ast.For) and any(getattr(n,"attr","") == "bring" and getattr(n.value,"id","") == "proposals" for n in ast.walk(loop)):
            for module in loop.iter.elts:
                for line in ast.parse(known[called(module.id,known)].read_text(encoding="utf-8")).body:
                    if isinstance(line,ast.Assign):
                        names, values = line.targets[0], line.value
                        pairs = zip(names.elts,values.elts) if isinstance(names,ast.Tuple) else [(names,values)]
                        kinds |= {value.value for name,value in pairs if getattr(name,"id","") == "KIND"}
    return kinds


def brought(to, root=HERE):
    """The files whose tick api.py brings, as often as it does."""
    return [n.value.id for loop in ast.parse(files(root)["api"].read_text(encoding="utf-8")).body
            if isinstance(loop,ast.For) and any(getattr(n,"attr","") == "bring" and getattr(n.value,"id","") == to for n in ast.walk(loop))
            for n in ast.walk(loop.iter) if isinstance(n,ast.Attribute) and n.attr == "tick"]


def server_kinds(root=HERE):
    """Every kind of task that the server can give. A part says it in api.py, a feature has its ID, and both may name another one for a task."""
    known, kinds = files(root), set()
    trees = {name:ast.parse(path.read_text(encoding="utf-8")) for name,path in known.items()}
    said = lambda node:{node.value} if isinstance(node,ast.Constant) and isinstance(node.value,str) else set()
    own = lambda tree:{kind for f in ast.walk(tree) if isinstance(f,ast.FunctionDef) and f.name == "waiting"
                       for n in ast.walk(f) if isinstance(n,ast.keyword) and n.arg == "kind" for kind in said(n.value)}
    for node in ast.walk(trees["core.tasks"]):
        if isinstance(node,ast.Call) and getattr(node.func,"id","") == "task" and len(node.args) > 2:
            kinds |= said(node.args[2])
    for node in ast.walk(trees["api"]):
        if isinstance(node,ast.Call) and getattr(node.func,"attr","") == "bring" and len(node.args) > 1:
            kinds |= said(node.args[1])
        elif isinstance(node,ast.For) and isinstance(node.iter,ast.Tuple):
            kinds |= {kind for part in node.iter.elts if isinstance(part,ast.Tuple) and len(part.elts) == 4 for kind in said(part.elts[1])}
    for tree in trees.values():
        kinds |= own(tree)
    for path in root.glob("features/*/manifest.json"):
        # One that names the kind of its tasks itself has none of its own ID.
        if "tasks" in json.loads(path.read_text(encoding="utf-8")).get("extends",()) and not own(trees["features."+path.parent.name]):
            kinds.add(path.parent.name)
    return kinds


class Timed(unittest.TestCase):
    """What goes on by itself is brought to the schedule by api.py, and none of it is forgotten."""
    def test_every_part_with_a_tick_is_brought_once(self):
        known = files()
        having = sorted(name.removeprefix("core.") for name,path in known.items() if "." not in name.removeprefix("core.")
                        and any(isinstance(n,ast.FunctionDef) and n.name == "tick" for n in ast.parse(path.read_text(encoding="utf-8")).body))
        self.assertGreater(len(having),10)
        self.assertEqual(sorted(brought("schedule")),having,"Each part with a tick needs its line with schedule.bring in api.py, and only one.")


def places(text):
    """The lists of a file under the comment that says what api.py brings. They are empty there, so that the file names nobody."""
    lines, found = text.splitlines(), []
    for node in ast.parse(text).body:
        if isinstance(node,ast.Assign) and all(isinstance(v,ast.List) and not v.elts for v in (node.value.elts if isinstance(node.value,ast.Tuple) else [node.value])):
            at = node.lineno-2
            while at > 0 and lines[at-1].startswith("#"):
                at -= 1
            if "What api.py brings" in lines[at]:
                found += [n.id for n in (node.targets[0].elts if isinstance(node.targets[0],ast.Tuple) else node.targets)]
    return found


class Places(unittest.TestCase):
    """Where the core asks others for something, api.py names who answers. A place that nobody fills would be silent."""
    def setUp(self):
        self.asked = {f"{name.removeprefix('core.')}.{place}" for name,path in files().items() if name.startswith("core.") for place in places(path.read_text(encoding="utf-8"))}

    def test_every_place_has_an_answer(self):
        rows = [row for node in ast.walk(ast.parse((HERE/"api.py").read_text(encoding="utf-8")))
                if isinstance(node,ast.For) and ast.unparse(node.target) == "(place, parts)" for row in node.iter.elts]
        answered = [ast.unparse(row.elts[0]) for row in rows if row.elts[1].elts]
        self.assertGreater(len(answered),10)
        self.assertEqual(sorted(answered),sorted(self.asked),"Each place needs one line with its answers in the table of api.py.")

    def test_no_place_takes_a_name_that_the_file_has_already(self):
        known = files()
        for file,place in (p.split(".") for p in self.asked):
            made = [n for node in ast.parse(known["core."+file].read_text(encoding="utf-8")).body for t in (node.targets if isinstance(node,ast.Assign) else ())
                    for n in ast.walk(t) if isinstance(n,ast.Name) and n.id == place]
            self.assertEqual(len(made),1,f"{file}.{place} is given twice.")

    def test_the_architecture_names_every_place(self):
        said = (HERE/"ARCHITECTURE.md").read_text(encoding="utf-8")
        self.assertEqual([p for p in sorted(self.asked) if f"`{p}`" not in said],[])


class Tasks(unittest.TestCase):
    """Each kind of task says on the page its own name and way to open it (look.js, taskKinds)."""
    def setUp(self):
        self.scripts = {str(p.relative_to(HERE)):p.read_text(encoding="utf-8") for p in [*HERE.glob("*.js"),*HERE.glob("features/*/page.js")]}

    def test_every_kind_is_brought_once(self):
        brought = [kind for text in self.scripts.values() for kind in re.findall(r"\{id:'([\w-]+)',name:'",text)]
        kinds = server_kinds()
        self.assertGreater(len(kinds),15)
        self.assertEqual({k:brought.count(k) for k in kinds if brought.count(k) != 1},{},"Each of these needs exactly one entry in taskKinds.")

    def test_tasks_js_names_no_kind_of_another_script(self):
        core = self.scripts.pop("tasks.js")
        others = {name for text in self.scripts.values()
                  for found in re.findall(r"\{id:'([\w-]+)',name:'|taskLists(?:\.(\w+)|\['([^']+)'\])=",text) for name in found if name}
        self.assertGreater(len(others),10)
        self.assertEqual(sorted(n for n in others if re.search(r"['\"`]"+re.escape(n)+r"['\"`]|taskLists\."+re.escape(n)+r"\b",core)),[],
                         "The script that brings it says everything about it.")


class Rules(unittest.TestCase):
    """The same rules on a small invented program, so that a mistake in this file is seen too."""
    START = {"apps/dome/manifest.json":'{"discovery":{"dome_lamps":{},"stars":{}}}',"apps/dome/__init__.py":"LABEL,THING = \"Dome\",\"roof\"","apps/__init__.py":"","apps/kit.py":"","core/__init__.py":"","core/stars.py":""}

    def small(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name,body in {**self.START,**text}.items():
            path = Path(folder.name)/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(body,encoding="utf-8")
        return Path(folder.name)

    def found(self, text):
        old, root = tidy(measure(self.small({}))), self.small(text)
        return grown(tidy(measure(root)),old,declared(root))

    def test_each_border(self):
        self.assertEqual(self.found({}),[])
        for says,text in {"“moon”. The core":{"moon.py":"","core/stars.py":"import moon"},
                          "“dome”. Nobody":{"core/stars.py":"KEY = 'dome'"},
                          "stars now has “dome”":{"core/stars.py":"def f():\n    from apps import dome"},
                          "pages.js now has “dome”":{"pages.js":"if(a.id==='dome')draw()"},
                          "desk.html now has “dome”":{"desk.html":"<script>show('dome')</script>"},
                          "features/comet/page.js now has “dome”":{"features/comet/page.js":"if(row.source==='stars')draw()"},
                          "stars now has “dome” ":{"core/stars.py":"KINDS = {'dome_lamps'}"},
                          "stars now has “dome”  ":{"core/stars.py":"def f(row):\n    return row['provider'] == 'Dome'"},
                          "An app takes":{"apps/dome/__init__.py":"from core import stars"},
                          "Only features may":{"core/stars.py":"from features import comet","features/comet/__init__.py":""},
                          "moon.py is new":{"moon.py":""}}.items():
            with self.subTest(says):
                self.assertTrue(any(says.strip() in p for p in self.found(text)),self.found(text))

    def test_a_feature_names_what_it_needs(self):
        text = {"features/__init__.py":"","features/tail/__init__.py":"","features/comet/__init__.py":"from features import tail"}
        self.assertEqual(self.found(text),["features/comet uses the feature “tail”. Name it under “needs” in the manifest."])
        self.assertEqual(self.found({**text,"features/comet/manifest.json":'{"needs":["tail"]}'}),[])

    def test_circle(self):
        self.assertEqual(circle(dict(a={"b"},b={"c"},c={"a"},d={"a"})),3)
        self.assertEqual(circle(dict(a={"b"},b=set())),0)


def write():
    old = said()
    now = tidy(measure())
    if wrong := grown(now,old,declared()):
        sys.exit("\n".join(["Nothing was written.",*wrong]))
    now.pop("names_feature")
    lines = json.dumps(now,indent=1,ensure_ascii=False)
    LIST.write_text(lines+"\n",encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:] == ["write"]:
        write()
    if sys.argv[1:] in ([],["write"]):
        now = tidy(measure())
        for what,number in (("Files of the program",len(files())),("in the largest circle",now["circle"]),("beside the core, not in a folder yet",len(now["loose"])),
                            ("places where the core needs a feature",sum(map(len,now["core_needs"].values()))),("places outside of apps/ that name an app",sum(map(len,now["names_app"].values()))),
                            ("things an app takes from the core past the kit",sum(map(len,now["app_takes"].values()))),("imports hidden inside of a function",now["hidden"])):
            print(f"{number:5}  {what}")
    else:
        unittest.main()
