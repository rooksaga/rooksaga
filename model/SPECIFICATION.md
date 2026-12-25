# Open Service Knowledge Model · draft 0.2.0

## Purpose

Represent the outcome people rely on, the things that deliver it and the evidence behind each decision. A system can implement the exchange without adopting a particular database, interface, vendor, discovery tool or AI provider.

## Exchange profile

A conforming document must pass exchange.schema.json (JSON Schema Draft 2020-12) and the graph rules below. The normative identifiers and field types are in catalog.json. Use UTF-8 JSON with unique member names. Producers must supply the exact version, a stable non-secret source namespace, and arrays named classes, locations, items and relationships. An empty array is valid. Limits in the schema apply to this draft.

Identifiers are opaque and case sensitive. Scope them by originating namespace, collection and local ID. An identifier remains stable through a rename. Do not reuse a retired identifier. Preserve the source namespace on reimport. Never use a hostname or IP address as proof that records from two sources denote the same thing.

## Meaning and structure

Each item must have a name, class, purpose and attributes. A purpose describes the effect or role worth remembering. Every built-in class has a stable key. The class tree groups kinds of things. Location parents instead describe physical containment. A location can have any depth. What runs on something stands where that stands, through any number of steps. So does a part, unless it has a location of its own. An inherited location is never stored or exported. If an item runs on several others in different locations, none is inherited. Neither tree may contain a cycle or a missing parent. Each collection must have distinct IDs. Custom class IDs start with x- and may reference a built-in or another extension as parent. A class label alone never establishes equivalence across namespaces.

Relationships have a source, a verb, a destination and a reason. Both endpoints must exist in the item set and must differ. Each directed triple occurs at most once. The inverse label is for reading the same assertion backwards. It does not create a second assertion. No relationship establishes responsibility by implication.

- depends-on records a requirement for a stated outcome.
- runs-on records where a workload executes.
- supports records a contribution without claiming failure impact.
- A network segment can have a location. Then the address of a device suggests where the device stands. A person decides, and a network that reaches over several places has none.
- routes-to records the destination of forwarded traffic.
- monitors records which target an observer checks.
- part-of records membership in a larger whole.

## Evidence and authority

An attribute is a string, integer or boolean. For a registered attribute its type must match the catalog in both values and evidence. Prefix application-specific attributes with an organization-specific name to avoid collisions. Evidence entries associate a field and observed value with a scoped source identifier and observation time. Producers should use an ISO 8601 timestamp with an offset. Keep disagreements even when one observation is preferred. Omit an unresolved selected value and retain the evidence. A blank choice must never silently become zero.

Two levels say how an item is, and they are never mixed. `states` is its lifecycle: a person chooses it, and it lasts. `now` is what the item is meant to do at this moment: it follows from operating times and planned outages, changes by the clock and is never stored. An item that runs on demand has no hours, so nobody can say whether it should run. An item can be active and resting, or phasing out and in maintenance. What monitoring sees is a third thing and is compared with `now`.

The catalog governs attributes. Each entry has a name, label, type, meaning and kind, and a unit when the value is a quantity. A quantity is always an integer in the unit of its entry. Producers convert before they write. Consumers may show another unit, but compare and export the stored integer. `aliases` lists names other products use. They help a person or an adapter author find the entry and never translate a value on their own. `product` marks an entry that only one product has. `since` gives the first version with the entry: files of version 0.1.0 may hold these names with any type. An integration must not add names, change units or use the prefix of an organization.

Some entries also say how records from different sources find each other. The catalog says this once, and an application only maps its data to the entries.

- `identifies` marks what can recognize a thing: `mac`, `number` or `place`. A place is an IP address or a full domain name. A plain name never identifies anything. Two network cards with different MAC addresses are different, even with the same IP address.
- `leads_to` marks a value that points at another thing, such as the address that a forwarding rule sends its visitors to.
- `connects` marks a value that names another thing, and so suggests a relationship: `as` is the relationship, `to` the attribute of the other thing that has this value, `within`, if given, an attribute that both share, such as the cluster. `to` can name several attributes. With `inside`, the other thing names a range and the value lies in it, and `of` says for which class that counts. With `port_after`, the number of the port follows after that sign. With `joined`, `to` names several attributes that the other thing has all of, and the value holds them together with that sign between them, up to the sign in `before`. An attribute marked `helper` only connects things and is not shown to people. The first one that somebody has decides. With `starts_there` the relationship starts at the other thing, as from a proxy to the machine behind it, and `shows` names the attribute that a person sees as evidence. `ask` is the question that a person has to answer first, where the value alone does not decide it. A person confirms the relationship.
- `lead` on a class names up to six attributes that lead on its page, in their order. A class without it takes the list of the class above.
- `opens` marks an address that a person opens in a browser.
- `glance` orders the few attributes that a person wants to see first. All others follow.
- `through_host` marks what a virtual machine shares with the machine it runs on, such as a switch port.
- A maker in makers.json can have `look_up`, its official page where a person looks up a device by its serial number. Software only shows the link. It never opens the page itself and never puts the number into the address.
- `form` says what a text has to look like: `mac` for MAC addresses, `place` for an IP address or a host name, `range` for a network such as 192.0.2.0/24, `hours` for a week of times with a time zone, such as Mon-Fri 17:00-23:00 (Europe/Copenhagen). What needs something else is available only while that runs.
- `least` and `most` are the limits of a number.
- `known` names a list of agreed names, such as makers.json for makers. Other spellings of the same maker count as the same value. What a source wrote stays in its record.
- `list` marks a text with several values, separated by a comma and a space.

An example: one source knows the MAC address of a camera computer, a second the MAC and IP address, a third a website that forwards to this IP address. Together they say which website the camera computer answers for. A counterexample: two records are both called "camera". Nothing follows from that.

A consumer may apply a local order of the sources per class and field, leave a source out, and make an exception on one item. The first source that says something counts. The ones below fill a gap. Prefer the nearest ancestor rule. Without a rule prefer reviewed manual data. If the primary is absent, mark fallback values provisional. If the highest available rank disagrees, leave the selection unresolved. Authority does not transfer across systems with the file. Preserve user review, correction and undo history locally.

## An example to read in both directions

A fictional astronomy club lets members reserve observing time. The booking service depends on the observing calendar because availability must be checked before confirming a slot. In reverse, the calendar is required by booking. If the calendar becomes unavailable the booking service is a candidate for investigation. The link alone proves neither an active incident nor an accountable individual.

## Processing boundaries

Preview imports before saving. Keep source records separate from local items. Require review of ambiguous identities, unsupported extensions, missing links and conflicting claims. A repeat import of identical records must not create duplicates. An update to the same source must preserve previous accepted evidence. Unknown version or unsupported semantics require an explicit diagnostic. A snapshot is an interchange of current inventory and evidence, not a database backup. Exclude credentials, session material and private operational settings. Review exported names, addresses, reasons and evidence before distribution.
