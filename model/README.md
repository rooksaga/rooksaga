# Open Service Knowledge Model · 0.2.0 draft

This is an experimental proposal from the Rooksaga project. Its working title carries no endorsement or formal standards status. It is designed for independent implementations.

## Try it offline

From this directory run `python3 validate.py examples/astronomy.json` with Python 3.10 or later. No account, package installation, network service or database is required. Run `python3 -m unittest discover -s . -p 'test_*.py'` to exercise the conformance cases.

Read [the specification](SPECIFICATION.md), [the catalog](catalog.json), [the exchange schema](exchange.schema.json), [the reference register](REFERENCES.md) and [the change process](GOVERNANCE.md).

## Reuse

Original text in README.md, SPECIFICATION.md, REFERENCES.md and GOVERNANCE.md is available under [CC BY 4.0](LICENSE-CC-BY-4.0.txt). Attribute the Rooksaga contributors, identify the draft and credit changes. Suggested attribution is “Open Service Knowledge Model 0.1.0 draft, Rooksaga contributors, CC BY 4.0, adapted with changes.”

The new catalog, exchange schema, synthetic test fixture, validator and conformance tests in this directory are licensed under [Apache License 2.0](LICENSE-APACHE-2.0.txt). Keep the applicable notices when redistributing. The licenses cover only the identified original contributions. Third-party specifications, referenced materials, brands, the surrounding application, its pre-existing guide and external adapters are outside these grants.
