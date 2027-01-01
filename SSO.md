# Optional OpenID Connect plugin

A new installation from [install/](install/README.md) starts with one local account, or with OpenID Connect from the first minute. There somebody enters the values on the first page or changes to them later in the App Store, and needs none of the lines below. Each time a sign-in at the provider has to work first. The rest of this page is for an installation whose settings stand in files. Basic is the default for existing private installations. Selecting oidc disables local sign-in entirely. The existing proxy gate can remain enabled. This plugin authenticates the user through the provider independently and never accepts forwarded identity headers. No provider-specific SDK or account password is required.

## Check the setup before switching

Your current sign-in stays active during all of this. Open the App Store as administrator, find **Access provider (OpenID Connect)** and choose **Set up and check**. Enter the address, issuer, client ID, client secret and groups there and choose **Save and check**.

- The settings are data of this installation. They are kept encrypted in the private app volume, readable by the application's account only, and never belong in the code or its repository. The secret is not shown again. An empty secret field keeps the saved one, unless the issuer or client ID changes.
- The history records who saved or forgot the settings, without any value. **Forget** removes them.
- Saved settings replace the OIDC_ variables below as a whole. The variables remain for installations that prefer them.
- Database backups do not contain the private volume. Keep the provider at hand to issue a new secret after a loss.

- It names missing or wrong settings, never their values, and shows the redirect address to register.
- It asks the provider for its settings and signing keys. A wrong issuer, an unreachable provider and a missing signing key each give their own message.
- **Test sign-in** opens the provider and returns. It shows the account's stable ID, the groups that arrived and the role they would grant. It creates no session and changes nothing. Open Rooksaga at its public address for this.
- It shows the APP_STORE_ADMIN line for the new account. Members of the administrator group do not need it. Set it only for an account that must stay administrator without any group, and in the same step as AUTH_PLUGIN. Set earlier, it takes the administrator away from the current sign-in.

A passed test uses the same rules as the real sign-in. It cannot see whether a proxy in front treats other people differently.

## Administrator checklist

1. Register a confidential OAuth2/OpenID provider in Authentik with a signing key, authorization code flow, PKCE S256 and client_secret_basic. Use a separate application from the forward-auth provider. Bind access to the groups you use below. Include groups as an array of names in the signed ID token for openid profile. Use stable subject identifiers.
2. Register exactly https://gallery.example.org/auth/callback with the actual public application host substituted. Keep the whole site behind HTTPS. Preserve callback parameters and cookies. Disable shared caching and redact query strings in proxy logs. Never publish port 8080.
3. Enter the settings in the App Store as described above. Or set the following in the private deployment environment and replace all examples. The issuer must exactly match discovery, including the final slash if present. Set the tenant to the existing installation's tenant so its evidence remains visible. Keep ACCOUNTS until the check passes. Preserve a secure rollback copy before removing it.

       AUTH_PLUGIN=basic
       OIDC_ORIGIN=https://gallery.example.org
       OIDC_ISSUER=https://login.example.org/application/o/gallery/
       OIDC_CLIENT_ID=replace-with-client-id
       OIDC_CLIENT_SECRET=replace-via-secret-store
       OIDC_READER_GROUP=visitors
       OIDC_REVIEWER_GROUP=observers
       OIDC_EDITOR_GROUP=keepers
       OIDC_ADMIN_GROUP=board
       OIDC_AGENT_GROUP=robots
       OIDC_TENANT=club

4. Check the setup as described above, with an account in the administrator group. Then set AUTH_PLUGIN=oidc. This one switch stays on the server on purpose, so that a mistake in the App Store cannot lock everyone out. If you also change APP_STORE_ADMIN, enter the stored app keys again, because they belong to the previous administrator setting.
5. Recreate the application after the database migration succeeds. Test a new browser session, a denied account and a recorded review. GET /auth/me returns the display name and stable issuer#subject. It also returns the role. Older basic reviews keep their original names. Do not rewrite them automatically.
6. If nobody can sign in at all, `bash emergency.sh` on the server opens emergency access for one hour. RESTORE.md has the steps. Way back: restore AUTH_PLUGIN=basic, the previous APP_STORE_ADMIN and the previous ACCOUNTS securely, then recreate the app. The same way helps if nobody can sign in because the main key is lost: sign in with the local account, start with a new main key in the App Store and enter the sign-in again. The saved sign-in settings can stay. They have no effect until the next switch. Keep upstream access controls active.

## Roles

The provider's groups decide what a person can do. Set at least one group. Leave out the roles you do not need. Each role needs its own group, and names must match exactly.

| Role | Can do |
|---|---|
| Reader | Read everything ordinary accounts can read. Every change is refused. |
| Reviewer | Also import evidence, record reviews and decide on matching records. For what a person looks after: accept suggestions and publish articles, unless an administrator switches that off. |
| Editor | Also keep the records: CIs, locations, relationships and articles, and decide what tools and assistants suggest. Prices, serial numbers, settings and rights stay with administrators. |
| Administrator | Also manage assets, contracts, classes, sources, users and groups, and apps. |
| Agent | Only what a registered agent may do. See Agent contract in APP_STORE.md. |

- Somebody in several groups gets the highest role. The agent group is the exception: it always restricts, whatever other groups are present.
- No matching group means no access. The same applies to a missing or malformed group list.
- Administrators need OIDC_TENANT and APP_STORE_TENANT to be the same organization.
- The exact account in APP_STORE_ADMIN is always an administrator, without any group. Keep it as the way back in when groups are wrong. Remove its access by changing that setting.
- A server that was installed before the role Editor existed has a compose file without OIDC_EDITOR_GROUP. Enter the group in the App Store instead, or copy the new compose file to the host. The list of addresses that an editor may use is in core/editing.py. Everything that is not named there stays with administrators.
- Any provider that sends group names in a groups list works.

With Basic sign-in each account in ACCOUNTS names its role instead: reader, reviewer, editor, administrator or agent.

    ACCOUNTS={"guide":{"tenant":"club","token":"replace-with-long-random-token","role":"reviewer"}}

An unknown role stops the application at startup. An account without a role can sign in but gets no access.

## Upgrade from a version without roles

Before this version every account could review. Do these steps **before** installing it. If the host updates itself from develop, do them before the change is merged. Earlier versions ignore the added role, so it is safe to set early.

1. Check that APP_STORE_TENANT and APP_STORE_ADMIN name an account you can sign in with.
2. Basic: add "role":"reviewer" to each existing account that should keep its rights, and "role":"agent" to every account listed in GRAPH_AGENTS or KNOWLEDGE_AGENT. Recreate the application.
3. OpenID Connect: nothing is required. OIDC_GROUP keeps working and its members stay reviewers. To use more roles, copy the new compose file to the host, rename OIDC_GROUP to OIDC_REVIEWER_GROUP and add the other groups. Setting both names stops the application at startup. An agent that signs in this way needs OIDC_AGENT_GROUP.
4. Install the version. Open /auth/me with each account and compare the role.

Going back to an earlier version gives every account review rights again, readers included. It also needs OIDC_GROUP. Remove reader and unregistered agent accounts first.

## Boundaries

A session lasts up to 15 minutes or until the ID token expires, whichever is earlier. After that the provider is asked again and the groups are read again. Sessions are kept in the database and survive a restart. The database holds only a hash of the key in the browser, so a copy or backup cannot be used to sign in. **Sign out** in the menu under your name ends the application's session and then opens the provider's sign-out page, if it has one. End the provider's session there too on a shared computer. When a session ends by itself, the page renews it at the next click and returns to the same place. If you have typed something, it stays, and a link offers the sign-in in a second tab. A removed group ends access when the session ends, at the latest after 15 minutes. An administrator can end a person's sessions at once with **Who is signed in** in the same menu. Remove the group at the provider first, or the person can sign in again. Changing the issuer, client ID, address or groups ends all sessions at the next restart. Keep the proxy's policy checks. A second redirect or consent screen is possible even with an active SSO session. All roles apply within one configured tenant. No token-based automation login yet. Add providers in the explicit registry in core/auth.py. This first adapter is bundled, not a marketplace installer.
