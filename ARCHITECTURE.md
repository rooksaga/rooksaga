# Rooksaga | Foundation decisions

## Starting point

A volunteer can tell us who fixed the telescope yesterday without knowing who supports the gallery. Preserve the repair as evidence. Ask who normally helps, let the respondent correct the proposed interpretation and record who reviewed it. Never silently appoint the volunteer.

The first release should reduce repeated interviews and make every support answer traceable. Measure time to a reviewed support model, questions per respondent, incorrect merges and unsupported claims. Compare against a manual review of the same fictional service.

## Implemented boundary

Rooksaga.html remains the standalone demo. Its shared-ID grouping is suitable only for curated examples. It has no connection to core/evidence.py.

The Python reference store uses SQLite to exercise ingestion and review semantics without a server. Run python3 -B -m unittest -v and node test.cjs. Use temporary files and synthetic observations only. Reviewer names are supplied labels, not authenticated identities. No enforcement against direct database edits.

    from core.evidence import Store
    store = Store(":memory:")
    oid, = store.ingest([dict(source="Garden club", serviceId="7", host="camera")])
    store.review(oid, "Who helps?", "Ask the club.", "Garden club", "Guide", "confirm")
    print(store.reviews(oid))
    store.close()

An observation is a distinct JSON snapshot. Reordered keys deduplicate. A return to a previous value reuses the original snapshot. A separate collection log will be needed to distinguish repeated sightings and determine freshness. No latest-state inference yet.

## Target design

1. A feeder submits source instance, external record key, collection ID, observed time and raw payload. The core assigns the authenticated source and installation boundary. Only approved transformations produce normalised attributes. Preserve original units and mapping versions.
2. Identity uses source-scoped identifiers. A matching name or local ID can suggest a link. A reviewer can accept, reject or undo the link without rewriting history. A source outage never retires assets.
3. Keep acquisition and ownership on assets. Track deployments on configuration items. Relationships have direction, validity, supporting observations and review state. Resolve authority per attribute. Surface disputed values with evidence.
4. Knowledge requirements describe ordinary questions, applicability and preferred evidence. Check permitted sources first. Ask the most relevant person one remaining question. Keep quotations, proposals, decisions and corrections separate. A rejection cannot become a fact.
5. The context API returns permitted claims with evidence IDs, gaps and uncertainty. Filter before retrieval and model use. Treat imported text as untrusted. No inferred permission to act. MCP will consume the same API.
6. Start with a modular FastAPI application and PostgreSQL migrations. Keep the existing browser demo available until the new interface passes the same scenarios. Test the API without an LLM. Optional model adapters must validate structured responses and prohibit fallback outside approved data boundaries.
7. Marketplace packages declare versions, permissions and supported observations. Start with local JSON fixtures. Later isolate collectors from the database, restrict network access and test compatibility before upgrades.

Host provisioning is external. Keep credentials, deployment addresses and private inventory out of Git. No service desk integration. An incident has a record of its own (see “What does not work”). Problem, change and conversational intake remain later modules. Licensing is undecided.

## A small core

Rooksaga is one program with one database, because one person has to run it at home. Inside it has three rings, and every
arrow points to the core:

```mermaid
flowchart LR
  doors["Doors<br>web page, assistants"] --> core["Core<br>records, gate, rights, decisions, history"]
  features["Features<br>what somebody can do with it"] -->|extension points| core
  apps["Apps<br>what connects a tool"] -->|app kit| core
```

- **The core is the folder `core/`.** It needs nothing that stands beside it, and `test_borders.py` checks that. Every file fetches from it by
  its name, such as `from core import inventory`.
- **The core never names a feature or an app.** It asks who has something to say, and works if nobody has.
- **The bottom asks nobody.** `rights` (who may do what), `attributes`, `week`, `clock`, `vault` and the kit for apps need only each
  other. `appstate` adds which apps are connected. Everybody may ask them.
- **An app is a folder in `apps/`.** It takes from the core only what `apps/kit.py` offers. The core finds it by what its
  manifest says that it can do, such as `logs.read`. [apps/README.md](apps/README.md) is the contract.
- **A feature is a folder in `features/`** with its program, its manifest, its page script and everything else that belongs only
  to it. It may use the core. What it needs from another feature stands under `needs` in its manifest.
- **The proof is the folder.** Without the folder of a feature that no other one needs, Rooksaga starts and all the rest works.

A feature plugs in at extension points. Its manifest lists them under `extends`, and `__init__.py` has the function of that
point. The start fails if one of the two is missing. `core/extensions.py` finds the features and asks them:

| Point | Function | What it is for |
| --- | --- | --- |
| `addresses` | `register(app, identity, connect)` | Its addresses. Those that an editor may use to change something stand in the manifest under `editors` |
| `background` | `tick(connect)` | Work that goes on by itself, asked for once a minute. What failed has to stay due, so that it is tried again |
| `assistant` | `for_assistant(db, tenant, state, ref)` | What an assistant learns about a CI. The answer stands under the word in `answers` of the manifest |
| `tools` | `tools()` | Tools for assistants, by name: `answer(connect, caller, …)`. Title and description stand under `tools` in the manifest. The door checks who asks and notes each call, and the connection only reads. What changes something stays a suggestion, and those are with the core |
| `map` | `counts(db, tenant)` | One number for each CI on the map |
| `tasks` | `waiting(db, tenant, state)` | What waits for a person because of it. The core decides who gets it. If it fails, the page names it by its `name` as missing, because a list that is not complete must not look as if all was done. The key begins with the id of the feature. A task that is older than the folder keeps its name, under `old_tasks` in the manifest |
| `missing` | `still_missing(db, tenant, state, ref)` | What only a person can say about a CI, as lines for its page. A line takes the place of the one of the core with the same `what` |

What waits is one row for each task, in the same form for everybody. The part says what it knows, and the core decides who sees it:

| Field | What it says |
| --- | --- |
| `key`, `version` | Which task it is, and which state of it. What somebody put aside or took over hangs on both, so a new version asks again |
| `title`, `ask`, `since` | What it is about, what to do, and the day it began |
| `item` | The CI it is about. Those who know its facts are asked |
| `who` | Somebody else to ask: `("owner", CI)` who looks after it, `("facts", CI)` for a CI that is not shown at the task, `("article", ID)` who keeps the article |
| `party`, `because` | A person or a group that was named for exactly this, and the rest of the sentence that says why, such as “is responsible for its contract”. If nobody is in it, the task goes to those above |
| `party`, `why` | The same with a whole sentence, such as “you sent this”. It stays with this party in any case, and an empty one says that nobody has it |
| `why` alone | The reason to show if nobody is found. Then the administrators get it |
| `administrators`, `full` | Only administrators are asked. Only an administrator can do it, so an editor does not see it among the tasks of others |
| `stays` | It cannot be passed on |
| `overdue`, `count`, `weight`, `page` | It is late. How many it stands for. How many services it touches, if `item` or `who` do not say it. The page where it is done |
| `priority` | Only for something that does not work. “High” and “Normal” come before everything that can wait |
| `note`, `cards` | The words of the person or assistant it came from. What has to be decided, one card for each |
| `more` | What only the page script of the part needs |

A part without a folder of its own gives the same form. `api.py` names those with `tasks.bring(…)`, and that list only gets shorter. In the same place a part can say what still uses a CI (`still.MORE`).

What goes on by itself, `api.py` brings with `schedule.bring(name, tick)`. Every minute each one is asked, one after the other in the order of that list,
and decides itself whether there is something to do. One that fails is named in the log and never keeps the others from their work, so
the nightly backup does not hang on anything else. What has failed for an hour stands in `schedule.stuck()`, and the feature `timed` makes a task of it. What another part does with a source that was just read stands in `runs.AFTER`.

Where the core asks others for something, the place is a list in the file that asks, and a comment there says what it wants. The list is
empty in that file. `api.py` names who answers, in one table and in this order, and without an answer the core goes on with less:

| Place | What the core asks for |
| --- | --- |
| `inventory.ALSO` | More about each CI in the list, such as what does not fit together, and more for the whole answer |
| `inventory.ARCHIVE` | The reason why a CI cannot be archived yet |
| `dots.FEEDS`, `dots.BESIDE` | Facts from elsewhere in the form of a tool, and more for the page of one CI |
| `impact.BOXES`, `impact.WAYS`, `impact.REMARKS` | Fields for the boxes on the map, how people get to a CI from outside, and a sentence for a CI that nothing depends on |
| `live.WORK` | How a service is, if that does not follow from its machines |
| `people.KNOWN_BY`, `people.OUTSIDE` | Whose account this is when it comes for the first time, and the groups that the access provider has |
| `groups.DECIDED` | Nothing. It tells others that a sign-in was decided. None of them gives a right or keeps anybody out |
| `duties.PARTIES`, `duties.HELPS` | Who is responsible for something else, and who helps from outside when a CI fails |
| `planned.TOUCHED` | More about those whom an outage touches |
| `written.CALLED` | The names under which people know their devices |
| `several.CONNECTED` | What is read at once from an app that was just connected |

A suggestion that changes several records with one decision has a kind, which `api.py` brings with `proposals.bring(…)`, so that a new kind needs no change in the core. A kind has these names, and may leave out those from `base` on:

| Name | What it says |
| --- | --- |
| `KIND` | Its word in the stored suggestion |
| `involved(c)`, `title(state,c)`, `rows(state,c,responsible)`, `warnings(db,tenant,state,c)` | Which CIs it is about, its headline, what would be saved, and what a person should look at first |
| `long(c)` | It holds more than fits on a card |
| `apply(db,user,c,author,account,note)` | Saves it with the functions of the pages, all or nothing |
| `base(state,c)` | Revisions of more records that must not have changed meanwhile |
| `priced(c)` | It contains prices or serial numbers, so only administrators read and decide it |
| `may(rights,c)` | Whether somebody who looks after what it is about may decide it |
| `facts(c)` | It changes facts of a CI, so its support team is asked first |
| `recorded(db,tenant,c)`, `overtaken(db,tenant,c)` | The suggestion with what was recorded meanwhile, and whether nothing is left to decide |
| `leads(db,tenant,c)` | Pages where a person finds what they accepted: `page`, `id`, `name`, and `at` if it is not to stand after the first CI |

Two lists are for others: `proposals.HINTS` holds what gives a text worth a look before a proposed change is accepted, and `proposals.AFTER` what is called when a decision was saved.

Its page script is `page.js`, loaded from the address under `script` in the manifest. Styles that it alone needs are `page.css`, from the
address under `styles`: they use the names of `look.css` and touch nothing that every page has. Each file is loaded for itself, so that one
with a mistake stops no other. In the script it adds a card to the page of a CI
with `ciCards.push({id, title, draw(box, ref)})`, and each kind of its tasks with `taskKinds.push({id, name, …})`:

| Field | What it says |
| --- | --- |
| `id`, `name` | The kind, and its name on the page |
| `open(t,boss)` | Leads to where it is decided. Without it: the CI, or the page that the task names |
| `button` | A text or `t=>text`: what stands on the button that opens it. Without it: “Open the CI” or “Decide” |
| `anyone` | `true`: whoever sees the task may open it. `false`: only who keeps the records. Without it: everybody if the task names no find and no page, else who keeps the records |
| `closed` | The sentence for those who may not open it. Without it “An administrator decides this.” |
| `first(row,t,{act,said,again,boss,person})` | Buttons in place of the one that opens it. It returns `false` if it has nothing of its own for this task, and `'all'` if nothing else of a task follows |
| `row(row,t,act,d)` | More buttons for who may do it (`d` is the answer of `/tasks`) |
| `apart` | `{title, draw(box,tell)}`: these are answered in a form of their own on this page and get no card each. `title` is the heading when only those are left |

A list that opens inside of its task is `taskLists[key] = box => …`.
A page of its own in the menu is `featurePages.push({area, group, name, draw(box, focus)})`, and its title and explanation stand under `pages` in the manifest.
Without an area and a group it stands in no menu, and a button leads there with `show(name, focus)`. A part on a page of the core is
`addAt(place, draw)`: the page names the place with `drawAt(place, …)` and knows nothing about who draws there.

| Place | Given to `draw` | Where it is |
| --- | --- | --- |
| `sources` | `box` | Settings, Sources: below the connected tools |
| `first-question` | `root, title` | Today, once something is recorded: above all parts, with the title of the page |
| `what-you-use` | `box` | Today, for who is not an administrator: a part of its own. Without a drawing there is none |
| `follow-up` | `box, question, done` | A CI, under the latest answer, if a language model is connected. Without a drawing the button for an article stands there |
| `import and export` | `box` | Settings, Import and export: below the articles from another system |
| `ci-buttons` | `bar, d, id` | A CI, in the row of buttons below its name, before “More” |
| `incident-ways` | `box, r` | An incident, at the top of the ways to get it working again |
| `missing` | `line, row, done` | A CI, in each line of “Still missing”, before its button |
| `locations` | `box, done` | Inventory, Locations, for administrators: above the tree |
| `ci-page` | `box, ref` | A CI, between what it is connected to and the latest answers |
| `duplicates` | `box, wait` | Decisions, Duplicates: below what was written down twice. `wait(promise)` while it loads, and `box.tell(n)` says how many are open |

A new point is added when a second feature needs it, not before. A feature that fails is left out of this one answer and named
in the log, and the answer of the core is given. Work on the database is undone for that feature alone.

The database stays one, with numbered steps: the tables of a feature are made by these steps and stand in the core's list of
what is kept, also without its folder.

An app is special only in its folder, on the page as well: its form in the App Store is `apps/<id>/page.js`, the article that
says how to connect it is `guide.json`, which the library collects, and what is special about a
kind of record stands under `discovery` in its manifest, such as what may change without being another thing. [apps/README.md](apps/README.md)
has both. A page or a file of the core that needs something asks for the ability, such as `logs.read`, and never for an app.

`test_borders.py` holds these rules. `borders.json` lists what still crosses a border from the time before. That list may only
get shorter: a change that adds something fails and says what to do instead. `python3 test_borders.py` shows the numbers.

## Decisions to carry between sessions

Read [the vision](VISION.md) for the outcome these choices serve. The demo
and SQLite notes above describe early experiments. The development app uses
PostgreSQL. Check the current implementation and open issues before assuming
a target design is complete.

- Start with one service and what users would miss. Reuse the shared graph
  across inventory, knowledge, and people. A service offering can have
  different commitments and a different Knowledge steward. Authorship,
  accountability, support and access are independent.
- Integrations propose mappings. Preview before accepting. A source ID is
  meaningful only within its source and instance. Use the nearest explicit
  class and field rule first. Proxmox leads on compute configuration by
  default. Node64 is secondary unless explicitly selected. Preserve disagreements.
- Keep Markdown and images under application rendering control. Preserve
  revisions and provenance. Suggestions require review. Keep an effective
  steward distinct from the steward recorded at publication.
- People and agents need the same evidence with different permissions.
  A duty gives a right in two places only. An owner reads the prices of
  what they own (`prices` in `owned.py`). And a person with the reviewer role
  decides about suggestions and articles of what they look after, as long as
  an administrator leaves that on (`Rights` in `core/duties.py`). It never opens
  assets, contracts, settings, people or rights. A shared machine gives
  nothing through one of its services, and a connection needs the owner of
  both ends, so nobody can widen their own right. Sign-in roles and
  provider groups govern access. What an editor may do beyond a reviewer is one
  list of addresses in `core/editing.py`. Everything else stays with administrators,
  also an address that is added later. Treat retrieved text as data.
  Confirm the source revision before acting. Keep sign-in separate from
  optional identity discovery.
- Prefer public terminology and portable mappings. Keep vendor migration
  rules in adapters. The [model kit](model/README.md) has its own scope.
- Treat app configuration as data. Enter it in the app and keep private
  settings and credentials in the private volume, outside Git.
  Test with invented examples.
  Verify the exact pull request head and development build. For an additive
  upgrade, verify a backup and restore rehearsal before migration. Check
  readiness and the running revision after deployment. Production, main
  and destructive changes require explicit maintainer approval.

## Facts, state and the gate

- **One gate.** Every value passes `attributes.gate`: typed, reported by an app or
  a computer, suggested by an assistant, or read from a file. The rules are in the
  model. What does not fit is left out and named.
- **Static facts are kept, the state of now is asked.** The model decides which is
  which (`kind: state`). `core/dots.py` joins the records of all apps by MAC address,
  serial number and address, never by a plain name, and keeps the result in
  `ci_fact` with source, reason and time. A row is written only when something
  changes. A silent tool changes nothing. `core/live.py` asks for the state and keeps
  nothing.
- **A new name is no new thing.** `core/named.py` keeps the earlier names of a CI and
  decides which of them still count: none that another CI has now. A record that a
  source calls differently is one question with one yes. So is a new record that has
  the address, the hardware ID or the roles of one that is no longer reported.
  No app decides about identity, it only says in its manifest how it knows a record.
- **What may be personal is a find only if somebody wrote about it.** An app marks such a kind of
  record with `written_only`, for example devices on the Wi-Fi. `core/written.py` compares each one with
  the published articles, the CIs and the assets while the source is read, and drops the rest before
  anything is saved or shown. Only their number is left. No app has a rule of its own for this.
- **Planned is not installed.** `version` is what runs, `planned_version` is what the
  automation asks for. `versions.py` puts them side by side and never makes one of both.
- **An attribute can suggest a relationship.** The model says it with `connects`, for example
  from the address where visitors arrive to the proxy that has it. `dots.connections` reads
  only that rule, so a new app gets suggestions without new code. A cable is one of these: the app
  reports `cable_end`, the network address of the device at the other end and the port there.
- **People rely on a service, not on the application behind it.** A rule with `"service": true`, such as
  `signs_in_at`, leads to the technical service if exactly one stands on the reported application. A
  connection that leads to the application itself is offered to move there. Without such a service, or
  with two, it leads to the application as before. No service is made up.
- **Only a thing is a question.** Each app says in its manifest under `dots` what a kind of
  record is: a machine (`is`), a thing of its `own`, a name that only `leads_to` something, or
  a `part` of the tool. Names and parts are evidence. They make no task and wait for nobody.
  A build fails if an app does not say it.
- **The word counts, not the tool.** What a record is about (`website`, `name`, `watched`) stands in the manifest of its
  app. `core/providers.py` collects it, and the rest of the application asks for the kind. A new proxy or a new monitoring tool
  needs no line outside of its folder. What else is special about a source, its manifest says.
- **The application cannot delete history.** It may only ask the database for a step (`forget_history`), and the step goes by the
  choice an administrator saved, never below 30 days for logs and one year for versions. What is old stands in one rule,
  `old_history`, for the look before and for the step. A new table that grows with time gets its line there.
- **One decision, one card.** `core/cards.py` turns what waits into a question with the values now and afterwards.
  "Afterwards" is worked out by the same rules that show a CI (`judged` in `core/inventory.py`), so the card and the inventory
  cannot disagree. An answer reads the source again and saves only what the person saw. `task_answer` keeps which records
  an answer wrote, so Undo can put back what was there, as long as nobody worked on it since. What a person corrects on a
  card is their own statement (`corrected`) and wins for this CI. The value of the source stays beside it.
- **A field of a contract is written once.** `contracts.py` holds type, lines and support, each field with its label,
  explanation and rule. The form (`fields.js`), the lines of a suggestion and the tool of an assistant are made from it.
  A new field is one line there. A contract from before is brought up to date while it is read (`grown`).
- **Advice never blocks.** `advice.py` says before saving, and for the connections that exist,
  what would be better. The rules and their words are in `model/advice.json`. A rule speaks only
  if it can name the better way. "It is right like this" is kept in `advice_answer`.
- **Reported is not recorded.** Facts and connections of tools stand beside the
  inventory. A person accepts what should become part of it.
- **An app maps, it does not decide.** It says for each kind of record whether it
  is a machine or leads to one. The joining part names no app.
- **A computer about itself** reports with a token that belongs to one CI and can
  do nothing else (`own_report.py`). `/report` and the program are the only
  addresses besides health and sign-in that need no signed-in person.
- **Two levels, and what is seen.** The lifecycle is chosen by a person and lasts:
  planned, active, phasing out, dormant, archived, retired (`care.state_of`). What
  something should do now follows from the clock: running, resting, on demand or in
  maintenance (`planned.should`). It comes from operating times and planned
  outages, is never written, and so nothing has to be switched back. What the
  tools see is a third thing and is compared with it (`hours.compared`). A planned
  outage is a record of its own (`outage_window`), only added to, with an ID that a
  change can refer to later. If its end is not known, it runs until somebody ends
  it, and on a chosen day it becomes a task.
- **Planned is not in use yet.** The connections of a planned CI can be recorded early. `core/impact.py` and
  `hours.beneath` leave them out of every answer about today and name the CI under `later`. Who decides about a
  planned CI still follows from the services that will need it.
- **Meant to run, may be interrupted, is interrupted.** Three times that are never
  mixed: operating times, maintenance window, planned outage. The first two are
  facts of a CI, the third is an event. Operating times come from below: what needs
  something runs only while that runs. A permission comes from above: something may
  be interrupted only when all that need it allow it. A window without a planned
  outage changes nothing, and silence in it is an outage.
- **Moments are UTC, a week is not.** The database, the server and every answer use
  UTC, also inside of a sentence. Only the page writes a moment, in the zone that
  the person chose (`units.js`). A weekly schedule keeps the time on the wall and
  its zone, or 17:00 would become 18:00 in summer. A day without a time, such as
  the end of a warranty, is the same day everywhere.
- **Today is the day of the person who asks.** The page sends its zone, and
  `core/clock.py` gives it to the database connection of that request. So `CURRENT_DATE`
  is right in every query. Work that nobody asks for has the zone of the
  installation, the variable `TZ`. Moments still arrive in UTC.
- **Names are asked for, not collected.** `public_names.py` takes the names that a
  tool reported for a CI and asks the public name service once a day where they
  lead. What it says is kept as an answer with its time, never as a CI or a fact
  of one. The usual address is the one that most names share. A failure keeps the
  answer before it.
- **Key and sign-in together.** Once an access provider is set up for assistants, a
  personal assistant needs both. The provider says who the person is, the key says
  which assistant asks, and both must belong to the same person (`personal.with_key`).
  A new key can be shown again for ten minutes. It is then in the memory of the process
  and never in the database. It lasts as
  many days as the administrator says now, never longer than it was made for.
- **A link to one decision.** A suggestion of a person's assistant comes with `/open/<id>`. The
  address says nothing and works for nobody else: it leads through the sign-in to one page that
  shows only what the own assistants suggested (`proposals.one`). Here Rooksaga itself knows that
  the person decided. It saves only exactly what was shown (`seen`). In a chat a card shows the
  same (`proposals.for_card`). A card cannot see the sign-in of a browser, so its button leads to
  that page. It decides itself only for a person who allowed that, and only what fits on it.
  The assistant of a reviewer is held to `Rights` twice: when it suggests (`proposals.within`)
  and again when the person decides.
- **An assistant that knows only the address.** With an access provider for people,
  Rooksaga gives out the access itself (`connecting.py`, OAuth 2.1
  with PKCE, RFC 9728, 8414, 7591). The assistant introduces itself, and that stores nothing:
  the client ID is the introduction itself. A person who is signed in sees which address gets
  the access and presses Allow. The code works once, for a minute, and lives in the memory of
  the process. Then Rooksaga makes a personal key that nobody sees, with an end, and gives an
  access for an hour and a renewal. The database holds only their hashes. A renewal that is
  used twice ends the connection. The rights are looked up at each question, as with any key.
  Before each renewal, so at least once an hour, Rooksaga asks the access provider whether the
  person may still come in and with which groups (`renewed`). A no ends the connection. What it
  shows there lies encrypted in the private folder and never in the database. If the provider cannot be
  asked, a connection lasts seven days at most. A sign-in gate has to let `/mcp`, `/assistants/token`, `/assistants/register` and
  `/.well-known/oauth-*` through. `/assistants/authorize` can stay behind it.
- **Backups of Rooksaga itself.** `core/rescue.py` alone makes and restores them. A backup is
  encrypted for the public half of a recovery key. The other half is shown once and is with a person only,
  so the server can open no backup, and the file may hold the main key. An administrator can choose
  an open file instead: without the main key, the private files and the secret settings, or with them. The rows go out as they are, with
  the checksums of the database steps. A restore takes the same steps, puts the rows in, and then takes the
  later steps, so there is no second way to convert old data. A step that does more than add needs a
  kept build of the version before it, named in `bridges.json`.
  `restore.sh` takes an older backup through it, and `test_steps.py` refuses such a step
  without it. `samples/` holds a backup of each release, and every build restores all of them.
- **Versions.** `RELEASE` and `version.sh` number them. A server can follow releases only, see DEPLOY.md. The server keeps the build of each release, and `step-back.sh`
  goes back to one on the same records. That works because steps only add, and it stops at one that did more.
- **The automatic backup.** `nightly.py` decides when, `targets.py` alone writes to a share, by SMB
  or NFS, and `core/rescue.py` makes the file as for a download. An administrator chooses the target in the settings, and it is tested
  before it is saved. The password lies with the private files. Each file is read back and compared, and
  only files that this installation made are ever removed. The operating times of the CI with the
  address of the target say whether it runs at that hour. A restored copy does not write until a person turns it on.
- **Emergency access.** `core/emergency.py` is the only way in beside the chosen sign-in. A command on
  the server opens it with a code for one use, and one browser is an administrator for an hour. It works
  without any sign-in service. Code and session are kept as checksums and are in no backup. Every
  administrator sees for seven days that it was used. Without accounts or provider settings the
  application starts and lets nobody in. Wrong settings stop the start.
- **What a page may run.** `core/policy.py` tells the browser: files of this application and the few lines
  that stand in the pages themselves, named by their checksum. So a script that got into a text does not
  run. Nothing in a page may carry a script or a style in a tag. Every page in `check_look.cjs` is opened under this rule.
- **The first start.** `install/compose.yaml` is the one file for a new installation, and nothing in it has to be filled in.
  `core/own_keys.py` makes the passwords of the database once, each in a volume that only the containers have that need it.
  With `AUTH_PLUGIN=local` there is one account in the database, with a slow checksum of its password (`core/local_accounts.py`). The page
  `/setup` makes it. It exists only as long as there is no account and asks for a code that only the log of the container shows.
  No backup holds the account. With another `AUTH_PLUGIN` in `.env` no code is needed (`core/first_page.py`): an administrator who
  signed in chooses how it begins, and everybody else is told to wait. Until then a sign-in writes no person down, so the
  installation counts as empty. So a program can install everything, and a person only chooses.
- **The sign-in at an access provider, chosen in the browser.** `core/first_provider.py` offers it on the first page, and later in the App
  Store for whoever began with a password. The values stay in memory until a person came back from the provider as an administrator
  through the group. `core/sign_in_check.py` holds that test for both places, because the provider sends everybody to one address. Then
  `core/settings.py` keeps the values encrypted and the program starts again. What stands in `.env` counts first, so with `AUTH_PLUGIN`
  there nobody can choose here. A restore keeps the sign-in that was chosen before it.
- **The way to a tool.** `core/reach.py` tries the name, the port and the answer of a saved connection, one after the other. The sentences belong to the container and not to a tool, so no app writes them again. The forms use them as well when a connection cannot be saved.
- **An update that converts.** `core/migrate.py` takes all missing steps in one transaction. Before the first one `core/copies.py` lets PostgreSQL
  copy the database into a second one beside it, which the application may not open. The last three stay, and a copy goes back by
  exchanging the names. The comment of the database says which version it had last and which step was the last one that did more than
  add. So an older version knows by itself whether it can still read everything. `check_copies.sh` tries all of this in every build.
- **A backup on the first page.** The application may not write a whole database, so the service `helper` of the one file does it
  (`core/bring_back.py`). Only the helper has the password of the owner. It starts with the installation, waits as long as the
  installation is empty, and ends for good afterwards. It listens on no network: the two meet at a socket in a volume of their
  own. The file waits there as it came, and the recovery key goes through the memory of both only. The rows, the files and the
  new tables come in one step, by the same `rescue.restore`. The settings of the backup lie encrypted in the private folder
  (`core/settings.py`), and what stands in `.env` goes first.
  If `.env` brings a sign-in, the one of the backup is left out, also what was saved for it in the App Store. The accounts are
  new then. If the provider is the same and lists its accounts to Rooksaga, the key of a person leads to the same person
  (`recognised` in `known_accounts.py`). Otherwise an administrator says once which person they are. Then the application ends, and Docker starts it with them.
- **Refused sign-ins.** `core/refused.py` writes down the first, the 10th, the 100th try of each kind within ten
  minutes, for administrators. It never keeps what was entered. Ten or more are shown on every page for a day.
- **Who may use a service.** `entitled.py` answers it for every page and every assistant, and also who may be affected
  when something stops. It has two sources. An app with the capability `groups.read` has `entitled(settings)` and lists for
  each application whether everybody may open it, which groups may, whether other rules count, and how many single people may. The app maps to these
  five, the core knows no product. An administrator switches it on (`entitled` in the manifest), and only the last answer is kept. It counts at once:
  the decision was made at the sign-in, so there is no task and no suggestion. Where no sign-in says it, a person
  writes it down (`may_use`, rows are only added), or accepts it as a suggestion of an assistant (`mayuse.py`, a new group in it is always a team). From a business service it follows confirmed relationships to its applications and
  stops there: what stands behind a technical service or another application serves that one. A name or an address of a person is never kept, and nothing says that somebody used something.
- **One of several is enough.** A person puts some of the "depends on" of a CI into a group and says how many have to run
  (`core/redundancy.py`, table `redundancy`, rows are only added). It is no class and no kind of relationship. `impact.stopping` alone
  decides what follows from it, for the pages, the map, planned outages, the live state and assistants: with a group a member that
  stops ends nothing as long as enough others are left. `hours.needed` is the same question from the other side, what a CI cannot do without, and
  `hours.reached` is everything it is connected to. Without a group both are the same. An older version does not read the table and counts every member as needed.
- **Which of these groups somebody is in** is taken from the sign-in (`entitled.belongs`), after it was decided and in a
  transaction of its own. Kept are only groups that open an application here, only the latest answer, and 30 days at most.
  It puts services first in the form for an incident, only that person sees it, and no right may ever be read from it.
- **Private files.** `core/vault.py` alone reads and writes them, encrypted with a main key that
  lies in a volume of its own. The database, exports and logs never hold a key or a private
  file. Whoever prints the settings of a connection sees "hidden" instead of the key. APP_STORE.md, "Encrypted keys", has the states and the way back.
- **A card in the chat.** `/mcp` serves one page, `card.html`, by the open extension "MCP
  Apps". The chat program shows it in a closed frame. It loads nothing and knows only the
  answer of the tool. Its button calls `answer_card`, which only the card may call, and that
  uses the same way as the page (`handover.answered`). It names exactly what was shown
  (`seen`), so nothing else can be saved. Rooksaga has no proof that a person pressed the
  button. It relies on the assistant, so the button needs "Suggest, and save what I accept".
- **One name for each model, without rules.** `catalogue.py` compares names without
  spaces, signs and case. For the rest a public list offers names, and a person
  says once which one it is. The answer is data by maker and text. The text on the
  asset is never changed: `called` is worked out when it is read, and what groups
  equal devices uses it. The list is always downloaded as a whole.
- **Rest, planned outage, outage.** Operating times and the time to start are
  facts like every other (`core/hours.py`). Outside of them something rests. A
  maintenance belongs to one change and is a planned outage. Silence inside of the
  operating times is an outage and is counted. What needs something else follows
  it, by the relationships that count for impact. "On demand" instead of a week
  means that being off is no outage at any time, and nothing is counted. What needs
  it is excused too, but only until a tool sees the thing itself running.
- **Outages of the past.** Live state is never stored. Kept is only the difference
  between what should have been and what was, once and after it is over
  (`outages.py`). An app that has `silences()` says when it got no answer, the core
  cuts out rest, planned outages and the time to start. `outage_watch` keeps what a
  tool watches, so "no outages" is never said where nobody looked. A row is never
  changed and leads to no task.
- **From the machine upwards.** `purpose.py` builds one chain for a machine:
  capability, service, software, machine, host. Software is a CI of its own, so an
  update or a move does not touch the service. A capability is proposed only where
  at least two services belong to it. Each line needs something that a tool
  reported or a person accepted. A name alone is no reason.
- **A model helps, it does not save.** It asks back (`talk.py`) and proposes what
  follows from an answer (`features/follow/`). The exact text is shown before it leaves,
  names become letters, and a person saves.

## Starter services

`model/services.json` holds typical services of a house, a club or a small
organization: a plain name, its purpose, what it usually needs, names of software
that point to it, and good first questions. `starter.py` compares these names with
items, confirmed records, parts of applications and what waits in Evidence. No
language model is asked.

Inventory > Services shows one list. A name of software counts as certain and is
ticked. A general word is shown apart and never creates a connection. A person
accepts the list with one click, and a service that exists already is connected and
not created again. A decision is kept in `starter_decision`. A declined service
comes back only when something new speaks for it.

The same list proposes the service of a program that was found on a machine (`applications.typical`). What is here
already comes first, then what is near it. For a program that the list does not know, a person can ask the connected
model. It gets the name of the program and the list, and Rooksaga compares the answer with the services here.

## Questions to people

`model/questions.json` says what people should be able to say about a service. Each question names what its answer
changes, what counts as an answer, what never does, and after how many months it is asked again. A question that
changes nothing does not belong there.

`questions.py` asks as little as possible. A person sees at most three questions, the ones about the services that most
depends on, under My tasks. They are not counted as tasks. "I don't know" and "This helps nobody" are answers, and the
question does not come back. A kind of question that most people call useless is no longer asked.

An agent with a delegation "Ask people" may ask one plain question about an item. At most three wait for one person. The
person answers in own words. The agent may turn the answer into fields, and the person checks them before they are saved.
The words are kept as they were said. An answer changes no record and makes nobody responsible.

## Passing on

"Not me" in My tasks passes a task to a person or a group, for this once or from now on. `core/handover.py` keeps the
question and the answer. Until there is a yes, the task stays with the person who had it, and after seven days without
an answer it is back in their list. A yes for longer replaces the record of that duty, so one place
says who looks after it. `core/duties.py` has the three duties of a service: owner, support team and Knowledge steward. A CI
takes them from its service, an empty one is answered by the next, and the closest record wins. Nothing new is stored for
them: two are links in the graph, the steward is the knowledge assignment of the service, and a library has a steward in
its own record. `core/responsible.py` reads these records and says whose something is, and why. If nobody was chosen, `core/assign.py`
reads one ordered list of rules by class and location. A rule says who is asked and never gives a right. A new process, such
as incidents, gets who it is from `finder_of` in `core/duties.py`. It never adds a field to a CI. Only an administrator or the
person who looks after an item can pass it on for longer.

## What does not work

`incidents.py` keeps one report per row and steps that are only added. There is no status field: `stand()` reads from the
steps whether it works, whether it is repaired and what is waited for, and `Desk` works out who has it (`core/duties.py`, `core/assign.py`),
the priority from how soon the service is missed, and the ways to repair it from articles, assets and contracts. None of that is
stored. What the tools said at the start is kept once, in the step `seen`, as evidence of that moment. An assistant only has the
kinds in `ASSISTANT`: it never confirms a service or a cause, and it never ends a record.

## What we pay for and what we use

`used.py` compares the lines of a contract with the places given away or with a number somebody read at the provider,
whichever is newer. Without either, the answer is "unknown", never "unused". Who has a place and every amount are
visible to administrators only. The spending on AI comes from the same function as the Usage page. A forecast needs at
least seven days and is always called an estimate. Nothing is bought, blocked or cancelled from here.

`subscribed.py` holds what a provider itself says about an account: licences, the end date and the mail domains. An app
with the capability `subscription.read` has `subscription(settings)`, which answers each reading on its own with a body or
one sentence why there is none. `provider_reading` gets a row only when an answer changed, and the last good one stays after a
failure. A person says which contract pays for the account (`provider_contract`). The contract is never changed: a different
end is shown beside it. The mail domains become facts of the CIs that the contract pays for, not CIs of their own. A
record that was in order in one reading and is not in a later one is a task, worked out from the readings and stored nowhere.

## Watched inside a machine

`core/inside.py` says that an application is watched because a tool looks at its containers. The tool reports their names as the
fact `watched_containers` of the machine. A container belongs to the application on that machine whose name it begins with,
word by word, and to nobody if two fit equally well. How it is right now is read from the open problems of the machine, which
`core/live.py` asks anyway. A problem that names the container is a problem of its application, one that names only containers of
others is not, and one that names none stays what it is: a conclusion. The answer says that the containers run, never that
people can use the application.

## Disks and storage

`core/storage.py` shows the disks of a machine, how full its storage is and which folders it has. It asks when somebody opens the
page and stores nothing. An app that can tell offers `storage(settings, want)` and makes each line with `storage.row`, which
checks the values. If the machine does not answer, the last known values are shown and called that. Folder names are shown as
the tool says them, because they often tell what a storage system keeps, such as the copies of another machine. Nothing is
concluded from such a name.

## Questions that take more than one answer

`interview.py` lets one question cover several things, for example an old and a new camera. It uses the tables of every
other question: `question.scope` names what needs an answer, and each row in `question_event` is one turn with the words,
who said them, for which parts, at which revision and through which assistant. There is no second store for a client.

- The question stays open until each part has an answer. "Not known" ends the task, not the gap.
- Somebody's new words replace their own earlier ones, which stay in the history. Different words of two people stay side
  by side until whoever looks after the item decides.
- A draft is private: only the person who wrote it, or whose assistant wrote it down, sees it. It does not go along when
  the question is passed on.
- Each turn names the last turn and the revisions that were on the screen. A stale one is refused. A request that is sent
  twice counts once.
- An assistant reads with `my_questions` and prepares with `write_down`. With `tell` it passes on what nobody
  asked for, and with `put_aside` a question waits until a day. Only the page saves an answer.

## How long devices get updates

A person asks, an assistant looks it up, a person confirms. `lookup.py` keeps one question per maker and model, so ten
equal devices are one question. Maker, model and the known pages of the maker leave the application, nothing else.
Rooksaga does not open the page itself.

How sure an answer is comes from the evidence: the address of the page and the model as it is written there. Only an
address that a person knows as one of the maker counts as the maker. An answer that is not sure enough cannot be
confirmed. After eleven months the assistant looks again, before a person is asked.

## Backups

Backup is a service with offerings. A switch on any service says “This service keeps copies”, and each offering promises up to
five things: how old the newest copy may be, a copy on another device, one in another place, how long old versions stay, and how
often a restore is tried. The answer to “What if it is gone for good?” is part of the care of a CI and chooses the offering. Without
an answer nothing is promised, and nothing is guessed.
One answer for a service counts for its programs, the machines they run on and their data. `backups.py` works that out along “depends on”
and “runs on” each time, and stores no inherited answer. The way ends at the next service and before what carries other machines. The most important
answer counts, “I can get it again” only if nothing on the machine is without an answer, and an answer on the CI itself comes first.
Proof has three steps: a copy was seen, a copy was checked, something was restored. Only a copy that was checked keeps a promise. A check
speaks for the newer copies for 45 days, because tools check again about once a month. A person who opened a copy checked it, too.
`offerings.py` compares promise and proof and works out what is left if a file, a device or a place is lost. It stores only what
people decided, in the same table as the copies that somebody wrote down. What has a copy is protected by the service and never
depends on it. The service itself does not work if no backup does: `core/live.py` learns that from `offerings.running`, which `api.py` names in `live.WORK`, and no machine turns red with it.

`copied.py` asks each tool once an hour for its jobs, its last runs and the copies it holds,
and keeps only the last answer. `backups.py` works out the rest and stores none of it: whether a backup is too old, why it
failed, what the copy of a machine takes along, and what one failure would take. For that it follows "runs on", "stored
on" and "part of" only. A broken cable takes no data with it, so "depends on" does not count here, and a backup never takes part in the impact
calculation.

A person adds only what no tool can know: what would be lost, a copy that no tool shows and the day on which somebody looked at it, and a restore
that was tried. There are no plans to maintain. Rooksaga makes, checks and deletes no copies.

## Autopilot

`core/autopilot.py` adds clear findings of one connection by itself. It is off without
a row in `autopilot_setting`, and it works only after a regular check. Four rules
are fixed in code: a new detail from the source that leads on it, a record that
fits exactly one item by MAC address or serial number, a connection between two
accepted devices, and a new machine or network from its own source.

It never writes a responsibility, a service, a state of an item or a retirement,
and it never asks a model. A decision of a person is not repeated or overruled.
If a run would change more than three records and more than a fifth of what the
source reports, it changes nothing. After three changes were taken back, it stops.

`autopilot_change` keeps each change with its rule, what was there before and who
turned autopilot on. While it is off, the same table notes what it would have done,
for a comparison with the decisions of people.

## What agents may do

The group of an agent decides. Every role has its own tools, and the check is made again on every call.

| Role | May | Never |
|---|---|---|
| Guest | Read what is open to chosen audiences, send feedback | See that anything else exists |
| Read | Read reviewed facts and published articles, send feedback | Change a record |
| Propose | Also propose, record observations, and answer feedback if a delegation allows it | Approve anything |
| Operate | Test a saved connection, preview discovery, read past runs, stop a connection | See an address or a credential, start or accept anything |

Operate is off until an administrator allows it, and is meant for a test server.

An **observation** has a time and a place. It is evidence and changes no fact. If it differs from a
reviewed fact and is newer, both appear under Quality.

**Every call is listed** with agent, tool, target and outcome, never with the question, the answer or a
token. One agent can ask 120 times in a minute. After that it is refused, and the list shows this once per
minute. The runtime role can only add rows, so entries stay. To shorten the list, the database owner deletes
rows of `agent_call` older than the period you choose. Nothing depends on them.

## Guests

A guest reads published, current articles of the libraries that are open to them,
and nothing else. The role comes from a group with the purpose Audience, which
follows a group at the access provider. A library names its audiences: all guests,
or certain groups. Without one it is for the team only, and the team reads all
libraries. An article can stay with the team although its library is open.

`core/reading.py` holds the one function that decides, for the page, search, pictures,
feedback and agents. `ROUTES` lists the few addresses a guest may use. Every other
address refuses, also one that is added later, and a test calls all of them. A
hidden record gives the same answer as an unknown one.

Guests get a page of their own (`read.html`): ask in own words, read, and say
whether it helped. The search uses words, not a model. An administrator can look at
the page as an audience, from Knowledge > Library > Manage libraries.

An agent group with the role Guest reads for chosen audiences and has three tools:
`about`, `search` and `get_article`. This is the access for a chatbot that answers
guests. It gets the contact of the library if nothing is described.
