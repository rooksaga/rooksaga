# Draft change process

The project maintainers currently steward this proposal. There is no independent standards body or certification program.

1. Propose a change with a problem statement, original definition, example, counterexample, provenance and compatibility impact. Use synthetic data.
2. Check for an existing concept, review license boundaries and distinguish exact matches from partial mappings. Specify direction and inverse wording for relationships.
3. Include matching schema, catalog and test changes with at least one passing and one failing example. Explain how older consumers handle the change.
4. Record the review decision, rationale and unresolved objections. Publish a new version instead of silently changing released meanings. Use patch versions for corrections, minor versions for additive changes and major versions for incompatible changes after 1.0. Consumers of this draft require exact versions.
5. Seek independent implementations, public review and a documented contributor and patent policy before declaring a stable standard.

## Attributes

An application never names an attribute. It translates to the catalog, and a build fails if it uses a name that is not there. To propose one, give its name, meaning, type, unit, kind, the classes it belongs to, an invented example, and the reason why no existing entry fits. Search the labels and aliases first.

- English, lower case, one idea per name, with the unit at the end: `disk_bytes`.
- One unit for each quantity. Never add a second entry for another unit.
- A product name only appears in `product`, for something no other product has.
- A name is never reused for another meaning.
- A name that is no longer used stays in the list with `replaced_by`, the name to use instead, of the same type and unit. Old records and files are still read. An application that uses the old name is refused.
- Write original meanings. Do not copy field lists of other products.

## Compatibility claims

Report the exact draft version, test suite and supported profile. Distinguish reading, writing and reviewing. Passing the bundled examples demonstrates those cases only. Keep implementation-specific mappings outside the normative catalog. Third-party extensions should use scoped identifiers and provide their own licensing information.

A class can get another label. Its key stays, and the old label moves to `earlier`, so that records stored under it are still read.

A class can read one attribute as another with `reads`. The domains of a forwarding rule are names that it accepts, and the domains of an application are its web addresses. The stored record stays as it is.
