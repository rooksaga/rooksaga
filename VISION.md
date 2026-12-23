# Rooksaga

**Infrastructure has a state. Now it has a memory.**

Rooksaga aims to give an organisation a lasting memory of how its technology
works, why it was built that way and who depends on it. People, applications
and AI agents should be able to draw on that memory, question it and help
keep it accurate as the world changes.

A monitoring tool knows that an astronomy club’s storage server is full.
A configuration file says where the cameras send their pictures. A volunteer
knows why the server must stay on until dawn. Who can tell a new volunteer
whether it is safe to restart it tonight?

A configuration database (CMDB) can list every machine and still leave that
question unanswered. Three tools count one server three times. Nobody links
it to the gallery. The procedure describes last year’s setup. When people
stop trusting the records, they stop correcting them and call the expert.

## One shared operational knowledge graph

A knowledge graph connects things through relationships people can follow.
Start with the gallery visitors use. Trace it through the application and
its running instances to storage, networks and physical equipment. Follow
the same connections back from a failing disk to every affected service,
the people responsible and the procedures they rely on.

Each connection has a history. We want to know what changed before a failure
and why a decision made sense at the time.

## Find the connections people have missed

Discovery may find a camera, an upload job and a gallery as three unrelated
records. We want AI to look across permitted evidence and propose the
missing service and the capability it supports. A **service** is something
people use, such as nightly image publishing. A **capability** is what the
club can do, such as share observations with the public. The capability
can survive a change of gallery software.

Show the proposed links, the evidence for each and what remains uncertain.
Check for an existing service under another name before suggesting a new one.
If the upload schedule suggests a dependency, ask the volunteer whether
images still reach the public when that job stops. A reviewer can accept,
correct or reject each link. People can draw the same map without AI.

## Keep that understanding current

**Discover.** Integrations should continually read infrastructure, cloud
platforms, applications and existing records. An integration can also teach
Rooksaga how to recognise an object, interpret a setting or ask a useful
question. A playbook describes what someone intended to install. It takes
fresh evidence to say what is running.

**Understand.** Compare observations with documents, configuration and
operational history. Recognise aliases and suggest dependencies. Prefer the
best source for each fact. A host platform can report allocated memory,
a purchase record can establish warranty coverage and a service owner can
explain why the gallery matters. Keep conflicting accounts visible.

**Remember.** Ask the right person only what is missing. Let them explain
exceptions, responsibilities and recovery steps in their own words or fill
in a form. Distinguish what was observed, reported, inferred and confirmed.
Keep the source and time of each claim, even after a correction.

**Explain.** A context engine should select the relevant evidence for each
question within the asker’s permissions. A visitor learns when pictures
may return. A volunteer sees the upload schedule, restart order and who
can help. If nobody knows the recovery time, both deserve to hear that.

**Improve.** When the storage path changes, flag the affected guide for its
knowledge steward. If teams disagree about the impact, the service owner
records the decision and its evidence. Have another volunteer test the
guide and check that the map and the agent’s answer reflect the correction.

## A conversation grounded in the graph

Start a conversation from any service, person, document or connection on
the map. Ask “What depends on this?” or “How do we know?” Rooksaga should
show the path through the graph and let you open the evidence behind
each step. Where a link is missing, ask a question instead of guessing.

We want the conversation to continue in the web app or in a connected
tool through the Model Context Protocol (MCP). In this optional **headless**
mode, people and agents can ask Rooksaga questions, pick up questions Rooksaga
has for them, answer later and offer context without opening Rooksaga.

### Let Rooksaga conduct the interview

With a language model connected, Rooksaga should lead a conversation in
the person’s own words. Start with a gap in the graph, explain why it
matters and ask one question at a time. Use each answer to choose the next
question. Skip what the evidence already explains.

> **Rooksaga** — The gallery guide says to wait until dawn before restarting
> storage. What happens to pictures taken during a restart?
>
> **Volunteer** — The cameras keep them until the next upload. We tested
> that last night.
>
> **Rooksaga** — Which cameras did you test?
>
> **Volunteer** — Only the new ones. I’m not sure about the older ones.
>
> **Rooksaga** — I understood that the new cameras kept their pictures.
> Recovery on the older ones is still unknown. Did I get that right?

Let the volunteer correct the summary, pause or suggest someone else to
ask. An agent can attach the test result. Without a model, people can
answer the same open questions directly.

Rooksaga should automatically link both contributions to the gallery, show
which claims they support or contradict, and draft or update a recovery
guide for review. An authorised person confirms a claim on the page in
Rooksaga. An administrator can also let one of their own assistants save
what they accept in the talk. Nobody can tell the person from the agent
there, so this is off at first, covers only what that assistant suggested
and showed, and the history names both. Rooksaga then records that decision
and closes the matching question. Conflicts stay open for review.

The next day the volunteer can ask, “Which ones are still untested?”
Rooksaga should resume from the linked records, check what changed overnight
and show the remaining gaps on the map. A different volunteer with access
can follow the same evidence without reading a private conversation.

The same permissions and review rules apply everywhere. Keep who said
what, which agent acted for whom and what changed. A repeated answer
never counts as independent evidence.

## Decisions we will defend

- **Context earns a record its place.** Preview discovery and review possible
  duplicates. A shared address cannot establish identity. Silence from a
  device cannot establish retirement.
- **People decide.** Agents may read or propose changes within their roles.
  They cannot approve their own work. Fixing the gallery once never makes
  someone responsible for supporting it.
- **Knowledge stays under your control.** Run locally, choose a local or
  hosted model and control what it may see. Every core workflow must work
  without AI. Changing providers must never cost you your interview history.
- **Build for independence.** Our goal is a self-hosted, open-source core
  without artificial user or record limits. Keep commercial support and
  slower tested updates optional. Never put export behind a subscription.
- **Make knowledge portable.** Develop an open reference model, documented
  REST and MCP interfaces and a marketplace for community integrations.
  A migration must preserve evidence without forcing another vendor’s
  terminology on everyone.

## How we will know it works

The development app already connects inventory, relationships, articles
and responsibilities. People can compare sources, trace dependencies and
review proposals. The full continuous cycle above remains our ambition.

Our first milestone is a complete service handover. Can a new volunteer
make a safe restart decision without calling the usual expert? Compare
time to a verified answer, questions asked, mistaken merges and unsupported
claims with and without Rooksaga. Repeat after a change. Check that a
guest learns nothing private. Speed cannot compensate for a wrong answer.

Prove this first in one small installation across several places. Households,
clubs and organisations should all benefit. Larger deployments must separately
prove scale, competing team responsibilities, separation of duties and audit
readiness. Avoid assumptions such as one owner for every service.

Over time, the same memory should support asset lifecycles, incident
investigation, recurring problems and planned changes. Version one can
succeed without a full service desk, autonomous repairs or a record of
every device.
