# Private development preview

Run on a clean development host with Docker Compose v2 and Docker Engine 28 or newer. Only the app publishes a loopback port. Use local access or an SSH tunnel. Basic authentication requires a protected transport. Use fictional data only. Do not expose this build publicly.

Create a local .env once in the checkout. The command refuses to overwrite an existing file. Keep the file private and retrieve the guide token locally from it.

    (umask 077; set -C; printf 'DB_PASSWORD=%s\nAPP_DB_PASSWORD=%s\nACCOUNTS={"guide":{"tenant":"club","token":"%s","role":"reviewer"}}\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env)
    docker compose up -d --build
    curl -fsS http://127.0.0.1:8080/ready

For a remote host run this on the client, replacing the alias if needed.

    ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8080:127.0.0.1:8080 rooksaga-dev

Visit http://127.0.0.1:8080 and sign in as guide with the generated token. Import the sample twice. Expect a single observation. Change the batch before changing the data. Reject a suggested contact, then confirm a correction. Restart the app and refresh to verify history. The data volume survives docker compose down. Never use the CI credentials outside a disposable runner.

The new UI records decisions per observation. There is no cross-source identity merge yet. The original HTML demo is separate. This preview uses static sign-in credentials. Managed identity remains future work. Dependencies are range-constrained, not locked. The CI stack check expects an empty database with dedicated CI credentials.

## Test an identity decision

Import the sample, then change only the source to Garden club and the name to Garden camera. Keep ID 7. The two sources produce a review question. Compare the evidence, link the records, reload and inspect the decision history. Undo and choose Keep separate. Both records and their contact histories should remain unchanged.

GET /identity returns equal-ID pairs across different sources in the authenticated installation. POST /identity accepts first and second sighting IDs, previous_id (zero for a new pair) and outcome (link, separate or undo). Use the same credentials and X-Rooksaga header as other writes. A 409 requires fresh evidence or a different decision. A link applies only to that pair of source records. It never propagates ownership or joins other pairs transitively. Later sightings retain the decision and show a reminder to check it. Matching different IDs and paginating large inventories are future work.

## Upgrading an existing preview

Use only the dedicated Compose PostgreSQL cluster. The migration job manages the muninn_runtime role and removes public schema creation and temporary table rights in this database. Never point it at a shared cluster. Back up the volume and verify a restore before upgrading. Keep DB_PASSWORD, the account tokens and the existing Compose project name unchanged. Accounts need a role since roles were introduced. Follow the upgrade steps in SSO.md first. Append one distinct password to the existing private .env if absent.

    (test -s .env && chmod 600 .env && ! grep -q '^APP_DB_PASSWORD=' .env && printf '\nAPP_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)" >> .env)
    docker compose config --quiet
    docker compose up -d --build
    docker compose ps -a

The migrate job must exit with status 0. Check /ready and review existing decisions. Never manually edit schema_versions. Applied SQL files are immutable. Add consecutive files and include them in Dockerfile and .dockerignore. Failures roll back the transaction. Stop the rollout and inspect the failing job before retrying. For an incompatible upgrade restore a verified backup into a separate volume with the matching release.

The runtime has SELECT and INSERT on evidence tables only. Tenant checks remain in the API. Database-level tenant isolation is not implemented.

## App Store

See [App Store setup](APP_STORE.md) for administrator binding and the optional OpenRouter provider.

## Standalone 0.1 demo
Rooksaga.html is the first sketch from the beginning of the project. It is not the application. Open it directly in a modern browser. Run `node test.cjs` for logic smoke tests. No dependencies or network. Use synthetic data only. Browser storage on file URLs varies. Export is a JSON snapshot for inspection, not a backup restore format.

The sample joins catalogue, deployment and support notes. A volunteer previously intervened. That does not establish support responsibility. Answer in ordinary English, check the suggested label and confirm. Revise to retain earlier evidence. Import a JSON array with source and service_id plus name, host, dependency or documentation. Values must be strings. Only use IDs shared across trusted sources. Exact JSON retries are deduplicated.
