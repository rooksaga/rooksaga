# Rooksaga

**Know why it runs.** Rooksaga remembers what runs, who depends on it and why, and it says where every fact came from. It runs on your own server and is still in development.

Website: [rooksaga.com](https://rooksaga.com)

Read the [product vision](VISION.md) and [foundation decisions](ARCHITECTURE.md).

## Standalone 0.1 demo
Open Rooksaga.html directly in a modern browser. Run node test.cjs for logic smoke tests. No dependencies or network. Use synthetic data only. Browser storage on file URLs varies. Export is a JSON snapshot for inspection, not a backup restore format.

The sample joins catalogue, deployment and support notes. A volunteer previously intervened. That does not establish support responsibility. Answer in ordinary English, check the suggested label and confirm. Revise to retain earlier evidence. Import a JSON array with source and service_id plus name, host, dependency or documentation. Values must be strings. Only use IDs shared across trusted sources. Exact JSON retries are deduplicated.

For the separate development application, see [development](DEVELOPMENT.md) and the [App Store](APP_STORE.md).

## Knowledge and portability

Open Knowledge for the guided astronomy example, class definitions, reference register and migration review. The [draft specification kit](model/README.md) runs independently of the application. See the [file review guide](adapters/README.md) for CSV, JSON and an optional table export profile.

## Licence

Copyright 2026 the Rooksaga contributors. Each part says what you may do with it:

| Part | Licence |
|---|---|
| The application, with its connectors, pages and articles | [GNU Affero General Public License, version 3](LICENSE) only |
| [model/](model/README.md): catalog, schemas, tools and tests | [Apache License 2.0](model/LICENSE-APACHE-2.0.txt) |
| [model/](model/README.md): its texts | [CC BY 4.0](model/LICENSE-CC-BY-4.0.txt) |
| [fonts/](fonts/) | The licence beside each font |

In short, and without replacing the licence: you may use, change and share Rooksaga, also in a company. If you pass on a changed version, or let others use it over a network, you have to give them its source code under the same licence. There is no warranty.

The licences cover the code and the texts, not the name Rooksaga or its logo.

Would you like to help? Read [how to contribute](CONTRIBUTING.md) first.
