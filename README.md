# Rooksaga

**Know why it runs.** Rooksaga remembers what runs, who depends on it and why, and it says where every fact came from. It runs on your own server and is still in development.

Website: [rooksaga.com](https://rooksaga.com)

Read the [product vision](VISION.md) and [foundation decisions](ARCHITECTURE.md).

## Standalone 0.1 demo
Open Rooksaga.html directly in a modern browser. Run node test.cjs for logic smoke tests. No dependencies or network. Use synthetic data only. Browser storage on file URLs varies. Export is a JSON snapshot for inspection, not a backup restore format.

The sample joins catalogue, deployment and support notes. A volunteer previously intervened. That does not establish support responsibility. Answer in ordinary English, check the suggested label and confirm. Revise to retain earlier evidence. Import a JSON array with source and service_id plus name, host, dependency or documentation. Values must be strings. Only use IDs shared across trusted sources. Exact JSON retries are deduplicated.

For the separate development application, see [development](DEVELOPMENT.md) and the [App Store](APP_STORE.md).

## Knowledge and portability

Open Knowledge for the guided astronomy example, class definitions, reference register and migration review. The [draft specification kit](model/README.md) runs independently of the application. Its original text is licensed under CC BY 4.0. Its schemas, synthetic fixture and conformance tools use Apache-2.0. These grants do not extend to the application or adapters. See the [file review guide](adapters/README.md) for CSV, JSON and optional ServiceNow export profiles.
