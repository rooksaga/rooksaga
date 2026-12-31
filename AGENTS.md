Read [VISION.md](VISION.md) for product direction and [DESIGN.md](DESIGN.md) before you change a page. The maintainer merges changes to VISION.md.

The maintainer wants to be challenged: name the need behind a new idea, the strongest doubt, the smallest version, and one or two sharp questions, before you write a story. Every idea then passes the check in [IDEAS.md](IDEAS.md) before it is built, also one of the maintainer. Say openly where it conflicts, and do not build a story that is marked `needs check` or `needs decision`. A pull request names its story and says what it does to the architecture.

The model in `model/` is the master. An app maps to it and never brings names, units or matching rules of its own. Parts that join several apps never name one of them.
The core stays small: a new function is a folder in `features/`, a new tool is a folder in `apps/`, and the core names neither. “A small core” in [ARCHITECTURE.md](ARCHITECTURE.md) has the rules, and `test_borders.py` holds them. Never put something on the list in `borders.json`.
Checking values is core. Everything passes `attributes.gate`: what a person types, what an app or a computer reports, what an assistant suggests and what a file brings. A new way in uses it too, and never brings rules of its own.
Use the common terms of ITIL and CMDB practice, and explain every one in plain language where it stands. Never use the product names, table names or texts of one vendor, and never name a vendor of a competing product in the documents. A change of a term or of what a page does also changes `words.json` and the library article about it. Preserve original evidence and conflicting statements. Never infer responsibility from participation alone. Require explicit review for proposed changes. Keep AI optional and replaceable. Use synthetic data and extension interfaces. Use only invented hobby scenarios for examples, fixtures, tests and demos. Never draw on the user’s work, employer, colleagues, systems or projects. Keep the platform independent of external service desks. Run node test.cjs after changes.
Everything about how Rooksaga works stands in the library that comes with it, `knowledge.json`. A function that a person can use or switch on is finished when an article there says what it is for, how to use it and how to undo it. The files on GitHub are for what somebody needs before Rooksaga runs.

Keep deployment state on the operator's VM. Git contains generic code, schemas,
documentation and synthetic fixtures only. Never commit live settings, service
addresses, account identities, credentials, evidence, exports or backups.

The application is licensed under AGPL v3 only, `model/` keeps its own licences. Never merge code or texts from outside before the agreement for contributors in [CONTRIBUTING.md](CONTRIBUTING.md) exists and the author accepted it. Before you add a library, a font or data from others, check that its licence fits AGPL v3, and keep its notice.
