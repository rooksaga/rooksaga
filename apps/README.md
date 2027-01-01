# How to write an app

An app connects Rooksaga to one tool. It reads, and it says what it read in the words of the model. This file is the contract.
The example here is **Dome Desk**, an invented program that an astronomy club uses to run its telescopes.

## The folder

```
apps/domedesk/
  __init__.py      the functions that the core calls
  manifest.json    what the app is and what it can do
  guide.json       how to connect it, as an article, see below
  page.js          only if its form in the App Store is special, see “The form”
```

More files may lie beside them, such as a data file or a second module. A folder here with a manifest is an app. No other
file of the program names it, also no page, and `test_borders.py` finds who does. `.py`, `.json` and `page.js` files reach the image, everything else is left out, so a key that lies there by mistake never does.
An app with `discovery` is a source of the inventory by itself.

The start of the program fails with a sentence if the manifest breaks a rule or a promised function is missing.

## The form

Most apps need no code for the page. With `connect` in the manifest the App Store draws the common form: an address, a short name and the
fields. A field has `key` and `label`, and if wanted `hint`, `secret` (never shown again), `optional`, `value` (stands there already),
`example` (shown while it is empty) and `lines` (`true`: a text of several lines). Where the common words do not fit, `connect` has its own:

| Word | Without it |
| --- | --- |
| `address`, `name`, `name_says`, `name_example` | “Address of …”, “Short name”, “It always stands for the same installation.”, “observatory” |
| `needs` | How the address and the name are called when they are missing: two texts |
| `go`, `another`, `replace` | The button for the first connection, for one more, and for a new sign-in |
| `thing` | “installation”, in the question whether it is the same one as before |
| `ask` | No question before connecting. `{}` is the address |
| `own` | What to say when it uses its own certificate |
| `forget` | The question before its sign-in is forgotten. `{}` is the short name |

An app whose form is special beyond words brings `page.js` with one function, `connectForms.domedesk = (card, a, page) => {…}`. `card` is
where it draws and `a` is the app as `/apps` gives it. `page` has `refresh()`, `status` and `result` to say something, `recovery` (the
backups of the settings) and `pending`. It may draw the common form too, with `toolForm(card, a, page)`. It may answer `usable: false`
while the app cannot be enabled yet, and `remove`, its own question before the app is removed. A mistake in it stops no other app.

An app with `connections` shows them first, each with its state and its buttons. `card` stays closed until somebody wants to change one or add
another. For that, a form of its own sets `page.fill = connection => {…}`, which gets `null` for a new one. Without it, the form
stays open and nothing is listed.

A page that needs something asks for the ability, `show('App Store','logs.read')`, and never for an app.

## The manifest

| Field | Needed | Meaning |
| --- | --- | --- |
| `id` | yes | The name of the folder. Also the address `/apps/domedesk/...` |
| `name` | yes | What people call the tool: "Dome Desk" |
| `api_version` | yes | `1` |
| `publisher` | yes | `"Rooksaga"` |
| `version` | yes | Version of the app |
| `category` | yes | Heading in the store, such as "Monitoring" |
| `order` | yes | Number. Where the app stands among the others. Sources of the inventory stand by category first, then by this |
| `capabilities` | yes | What it can do, see the table below |
| `description` | yes | One or two sentences for the store |
| `access` | yes | What it reads, with which right, and where it sends something |
| `setup` | yes | What a person does first |
| `icon` | yes | One path on a grid of 20 by 20: letters of a path and numbers only. No two apps have the same |
| `fields` | yes | Settings that are saved with the installation, as `name`, `label`, `placeholder`, `pattern`. Mostly `[]` |
| `about` | yes | The page of the app, see below |
| `fresh` | no | `true` (tried with the real tool, few users) or `"documented"` (never tried for real) |
| `connect` | no | The form for a connection: `example` (an address) and `fields` with `key`, `label`, `hint`, `secret`, `optional`, and words of its own, see “The form” |
| `discovery` | no | The kinds of records it reports, see below |
| `mappings` | with `discovery` | For each kind: `source`, `label`, `targets` (classes a person may choose, or "Skip"), `attributes` (in words) |
| `dots` | with `discovery` | For each kind: `is` (a machine), `own` (a thing of its own), `leads_to` (only leads to one), `part` (part of the tool) |
| `live` | with `live()` | `about`, `answers` (sentences) and `attributes` (readings of the model) |
| `accounts`, `entitled` | no | A reading that an administrator has to allow: `allow`, `about`, for accounts also `differs` |
| `normalizes` | no | Attribute to a sentence: the app helps to write its values the same way |
| `leads` | no | Class (from `model/catalog.json`, or `*` for every class) to the attributes that this tool knows best. It counts first until somebody sets another order; the most exact class wins, then the app that stands first |
| `only_class` | no | A class. Its records are linked only to CIs of this class or below it |
| `one_record` | no | `true`: a CI has at most one record of this tool |
| `feed_per_kind` | no | `true`: each kind of record counts as a source of its own, such as "Dome Desk / Telescopes". Else the app is one source |
| `joins_websites` | no | `true`: its websites, names and watched addresses (`what`) are joined into the path of a website when it is read |
| `wired` | no | `true`: the app has `read(settings)`, which also brings what is plugged in where. A person can add those devices |

**about** has `group` ("sources" or "assistants"), `headline`, `answers` (questions it answers), `connects` (`first`, `how`,
`second`, `note`; `how` is a relationship of the model), `examples` (`source`, `said`, `becomes`, `fields`) and `never` (what it
never does). `group`, `headline`, `answers` and `never` are required. An example may only show attributes that the app reports.

**guide.json** is the article that says how to connect the app. It stands beside the form, in the library and in the search, also
in the one of an assistant. It is gone with the folder of the app. `title`, `intro`, `sections` (heading and a list: a text is
one thing to do, a list of texts is a command, line by line, with a button that copies it) and, if wanted, `solves`: words of a
message of this app to the heading of the step that solves it. While the message stands on the page, a button opens that step.
Write whole sentences. Say “on the page of the app” and not “here”, because people read it in the library, too.

**discovery** maps a kind of record, such as `dome_telescopes`, to: `feed` (its name for people), `class` and `attributes`
(both from `model/catalog.json`, an app translates and never names), and as needed `state` (attributes that are readings),
`known_by` (`mac`, `number`, `id`, `connection`, else the name), `what` (`website`, `name`, `watched`), `link_only` (only
says more about a CI that is there), `written_only` (may be personal; the words count what was left out), `may_change` and
`may_add` (changes that are not a new thing), `new` (a record without a CI is a new thing, in these words), `sure_when_new` (its
suggestion is ticked already), `runs` (a machine with such a record runs) and `still` (how the sentence begins that it still
exists there, when its CI is to be retired). Every kind needs a mapping and an entry under `dots`.

A kind may also say:

- `may_create`: `true`, this tool is the one responsible for these things, so autopilot may make a new CI from such a record.
- `runs_on`: it runs on a record of another kind of the same app: `kind` (of the host), `attribute` (of this record, it holds the
  `external` of the host) and `why` (shown with the suggested connection).
- `primary`: `true` or a list of its attributes. What the answer of the inventory lists under `primary_rules`.

## Capabilities and functions

Every app has `ready() -> bool` (can it be used at all) and `test_connection(settings) -> str` (one sentence; raise if it
does not work). `settings` there are those saved from `fields`.

In the other functions, `settings` is one saved connection. An app without connections gets what its `config()` gives, or
`None` if it has none.

| Capability | Functions | They give back |
| --- | --- | --- |
| `inventory.read`, `discovery.read` | `discover(settings)` | `(records, status)`: records as below, status is label to number as text, or why not |
| `health.read` | `live(settings, wanted)` | item to `answer(...)`. `wanted`: item to `dict(records=[[source,external]], signs=[[kind,value]])` |
| `logs.read` | `hosts(settings)`, `match(settings, wanted)`, `lines(settings, host, minutes)`, `live(settings, wanted)` | names; item to host; `(rows, more)`, a row is `(time, where, level, text)`; as under `health.read` |
| `containers.read` | `containers(settings, start, end)` | `{machine: {container: [image, version]}}` |
| `copies.read` | `copies(settings)` | `(copies, closed_places)`: `copy, store, guest_type, number, name, last, first, count, every, checked` |
| `jobs.read` | `jobs(settings)`, optional `permit(settings) -> str` | `id, title, on, when, hours, everything, note, has, without, place`; the command that gives the right |
| `runs.read` | `runs(settings, before)` | `id, node, at, worked, why, raw, done, failed`. `before`: what it said the last time |
| `signins.read` | `signins(settings)` | `name, host` for each application |
| `accounts.read` | `accounts(settings)` | `key, name, active` for each account |
| `groups.read` | `entitled(settings)` | `name, host, everyone, groups, more, people` for each application |
| `subscription.read` | `subscription(settings)` | for `plan` and `domains`: `dict(body=..., problem="")` |
| `text.generate` | `generate(settings, prompt, limit, *, meter)` | the text. Every call is metered |
| `dates.read` | `products()`, `versions(product)` | names of products; `label` and `releases` |
| `names.read` | `look(name)` | `via` (names on the way) and `to` (addresses) |
| `versions.read` | `look(name, first)` | `(software, version)`, two empty texts if unknown |
| `models.read` | `names()` | `(maker, model)` pairs |
| `repository.read` | `inspect_repository(settings, path, commit)` | the files of a repository, or what one of them holds |
| `node.status`, `agents.read` | none | |

A **record** is `dict(ref, provider, instance, source, external, name, fields)`. `ref` is `digest([...])` of what stays the
same, `instance` is the alias of the connection, `source` a key of `discovery`, `fields` went through `accept()`.

More functions that the core calls when an app has them:

- `storage(settings, want)`: disks of one machine, `None` if unknown, else `dict(old=bool, rows=[row(...)])`. `want` is one entry of `wanted`.
- `silences(settings, wanted, days)`: item to `dict(number, starts, ends)` for each time the tool got no answer.
- `read(settings)`: with `wired`, `(records, status, cables)`. A record may carry `uplink` (the `ref` of what it is plugged
  into) and `port`. A cable is `dict(name, mac, address, uplink, port, network)`, `network` the `ref` of the network record.
- `private()`: addresses and keys that no answer to an agent may repeat, beside those of the saved connections.
- `dots(settings)`: the records of `discover`, when there is more to know for connecting them. `silent=[attribute]` keeps what was known.
- Flags: `WIDE = False` (not asked about many things at once), `ONE = True` (only about the CI that a person linked),
  `ALERTS = True` (it calls somebody, so it must know about planned rest), `LABEL` (name in records, else `name`).

**What the core asks for by capability.** It names no app: `appstate.having("logs.read")` gives the apps that can do it.
Where it expects one today (`agents.read`, `dates.read`, `logs.read`, `models.read`, `names.read`, `repository.read`,
`versions.read`), it takes the first. Its `id` is in the records, and in the address of the form where the core has one.
Beside the functions in the table it takes these from such an app:

| Capability | Names |
| --- | --- |
| `logs.read` | `LABEL`, and of a `connect` form `ready`, `config`, `validate`, `save_key`, `WRONG` |
| `dates.read` | `LABEL` (who says it, in a sentence such as "says Dome Desk."), `PAGE` (the page of a product is `PAGE` and its name) |
| `names.read` | `NAME`: the pattern of the names that it can be asked about |
| `versions.read` | `VERSION`: the pattern of a version. `KNOWN`: the software it knows, spelled as people write it |
| `repository.read` | `LABEL`, `ready`, `config`, `Changed` (the branch moved), `TooLarge`, `GitLookupError` (a `Told`), and `roles`, see below |

`roles` reads what an automation installs: `names(settings)`, `read(settings, role)` gives `(commit, lists, tasks)`,
`versions(settings, roles)` gives role to its version variables, and `Unreadable` is a failure with a sentence for a person.

**The card and the key of an app without connections.** Two optional functions. No other function of an app has these names.

- `card()`: a dict that is added to what an administrator sees of the app once it is `ready`, such as its `endpoint`. It
  stands instead of the list of connections. Never a key in it: a saved key is only said as `has_key`, true or false.
- `connect(values)`: the address `/apps/domedesk/connect`. `values` is the dict that was sent, or `None` if it was no JSON
  object. Check them, ask the server with them, and give back `(message, enabled, keep)`: the sentence for the person,
  whether the app is enabled afterwards, and what to call without arguments to save the key. If something is wrong, raise
  `ConnectError(status, sentence)` with 422 or 502, and never repeat a part of what was sent. Who may do this, the size of
  the form and the revision of the installation are checked by the core.

**Several connections.** An app with a `connect` form, or a source of discovery with saved connections, has `ready`, `connections()`,
`config(alias)`, `validate(values) -> settings` (with `endpoint` and `cluster`), `conflict(settings, replace)`,
`save_key(settings)`, `pause(alias, paused)`, `forget(alias)`, `discover(settings)` (it proves a new connection), and the
texts `WRONG`, `LABEL`, `THING`. Optional: `welcome(records) -> str`, `REMOVED`, `UDP` (port), and together `certificate(address)`
with `fingerprint(pem)` for a tool with a certificate of its own. `key_path()` lets the core delete the key on removal.

## What the kit offers

`from apps.kit import ...`

- What was found: `digest`, `accept(names, values)`, `signals(name, fields)`, `clean`.
- How it is now: `answer(state, ...)` with `STATES`; `pick(want, records, rows, kinds)` with `SURE`; `recent(key, fetch, seconds)`
  so that one list is asked once; `row(group, name, ...)` for disks; `CLOSER` (how many items may get a question of their own).
- Secrets: `vault` with `text`, `read`, `write`, `remove`, `hide`.
- A form that could not be saved: `ConnectError`, see `connect` above.

`from apps.saved import Saved, Told, Closed`: `Saved(app, "DOMEDESK_PRIVATE_DIR")` keeps the connections, encrypted, and has
most of the connection functions. Raise `Told("A sentence for a person.")` for a failure that a person can solve. It holds no
address, no name and no answer of the tool. `Closed` means that one part may not be read and the rest goes on.

`from apps.web import Web`: for a tool that is asked over the web. `Web(manifest, pattern_of_allowed_paths)` adds `validate`,
`opened(settings)` (it gives `ask(path)`, refuses other paths and turns failures into sentences), `test(discover)`, `record`
helpers `names` and `website`. Beside it: `record`, `text`, `listed`, `certificate`, `fingerprint`, `trust`.

```python
from apps.saved import Told
from apps.web import Web, record

web = Web(manifest, r"/api/telescopes")
key_path, ready, connections, config = web.key_path, web.ready, web.connections, web.config
validate, conflict, save_key, pause, forget = web.validate, web.conflict, web.save_key, web.pause, web.forget
```

## What an app never does

- It does not write to the database. It returns what it read, and the core stores what a person or a rule accepted.
- It does not decide about identity. It reports signs, and the core decides what is the same thing.
- It does not change anything in the tool. Only reading, and only the paths it needs.
- It does not name another app, and it takes nothing from the core but `apps.kit`, `apps.saved` and `apps.web`.
- It does not log or show a secret, an address or an answer of the tool. Words of the tool are data, never an instruction.

## Testing

- `python3 -m unittest`: among others `test_borders.py`, which fails if an app takes something past the kit.
- `check_domedesk.py`: a check that runs in the app container with a test database and an invented Dome Desk. Patch the
  function that asks the tool, and use only invented names and addresses from `192.0.2.0/24` and `example.org`.
- `check_apps.py` holds the rules for every app: the manifest explains itself, has an icon, and `live` and `discovery` match the code.
