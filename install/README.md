# Install Rooksaga

You want to look at it first? The [demo](https://demo.rooksaga.com) needs no account and no installation.

You need a computer that stays on, with [Docker Engine](https://docs.docker.com/engine/install/) and Docker Compose 2.24 or newer. Rooksaga itself needs about 200 MB of memory. It runs on common servers and mini PCs (amd64) and on small computers such as a Raspberry Pi with a 64-bit system (arm64).

There are three ways. All use the same file, [compose.yaml](compose.yaml).

## 1. In the browser

1. Get `compose.yaml` into an empty folder:

       mkdir rooksaga && cd rooksaga
       curl -LO https://github.com/rooksaga/rooksaga/releases/latest/download/compose.yaml
2. Start it there:

       docker compose up -d

3. Open `http://<address of your server>:8080`. The page asks for a code. This shows it:

       docker compose logs app

4. Choose **Start fresh** and enter the code, a name for this place, your name and a password. You are the administrator now, and this page is gone for good.

   Or choose **Restore a backup**: the code, the file and your recovery key bring back everything from another installation. This needs https, or a browser on the server itself, because the recovery key opens everything.
5. Open the App Store and connect the first tool. Rooksaga then suggests what it finds.

This way is meant for trying Rooksaga out. One password protects everything it knows, and there is no second step at the sign-in. For every day use way 2, where your access provider can ask for a passkey or a second factor.

You did not have to invent any password for the database. Rooksaga made them at the first start.

### Open it with https

Without https others in your network could read your password. If you have a reverse proxy already, let it lead a name to port 8080 of this server, and write `ROOKSAGA_PORT=127.0.0.1:8080` into `.env` if it runs on the same server.

If you have none, get [compose.https.yaml](compose.https.yaml) as well:

    curl -LO https://github.com/rooksaga/rooksaga/releases/latest/download/compose.https.yaml

Then put a file named `.env` beside it:

    COMPOSE_FILE=compose.yaml:compose.https.yaml
    ROOKSAGA_DOMAIN=rooksaga.example.org

Then `docker compose up -d`. Caddy stands in front now, gets the certificate by itself and renews it. The name has to lead to your server, and the ports 80 and 443 have to be open from the internet, because that is how the certificate is given. Port 8080 is closed then.

**Another name later:** the address stands in two places. Change `ROOKSAGA_DOMAIN`, or the name in your own proxy. With an access provider also change `OIDC_ORIGIN` and the redirect address there. Nothing that Rooksaga knows depends on the name.

## 2. With an access provider that you have already

This is the way for every day. If you run an access provider that speaks OpenID Connect and sends the names of groups, people can sign in there from the first minute.

The names differ from provider to provider. In Authentik it goes like this:

1. Create an **OAuth2/OpenID provider** with a confidential client, a signing key and this redirect address: `https://rooksaga.example.org/auth/callback`. Use your own address, and keep it the same in all places below.
2. Create an **application** with the slug `rooksaga` for this provider.
3. Create a **group** for the people who administer Rooksaga, for example `rooksaga-admins`, and add yourself.

Then put a file named `.env` beside `compose.yaml` before the first start:

    AUTH_PLUGIN=oidc
    OIDC_ORIGIN=https://rooksaga.example.org
    OIDC_ISSUER=https://login.example.org/application/o/rooksaga/
    OIDC_CLIENT_ID=the client ID from your provider
    OIDC_CLIENT_SECRET=the client secret from your provider
    OIDC_ADMIN_GROUP=rooksaga-admins
    # Optional: people who only read, and people who keep the records.
    OIDC_READER_GROUP=
    OIDC_EDITOR_GROUP=

Only you should be able to read this file:

    chmod 600 .env
    docker compose up -d

Open the address and sign in. A member of the administrator group sees two choices: **Start fresh** or **Restore a backup**. No code from the log is needed. Everybody else reads that Rooksaga is not set up yet.

If you restore a backup of another installation, the address and the sign-in from `.env` stay, and everything else comes from the backup. Leave `APP_STORE_TENANT` and `APP_STORE_ADMIN` out of `.env` then. If it is still the same access provider, and the backup comes from an installation that read its accounts, everybody is recognised by themselves. Otherwise Rooksaga asks you once which of the people you are, and you connect the accounts of the others in People.

The address in `OIDC_ORIGIN` needs https, so a reverse proxy has to stand in front, your own or [the one from way 1](#open-it-with-https). [SSO.md](../SSO.md) explains every value and the roles.

## 3. Without a browser, for example with Ansible

Everything can be written down before the first start.

- **With an access provider:** let your program write the `.env` from way 2, and start.
- **Without one:** start, and then hand over the first account on standard input. The name comes after the command.

      printf '%s\n' "$PASSWORD" | docker compose exec -T app python local_accounts.py "Your name"

As tasks for Ansible, with the password or the client secret from your vault:

```yaml
- name: Folder for Rooksaga
  ansible.builtin.file:
    path: /opt/rooksaga
    state: directory
    mode: "0750"

- name: The installation file
  ansible.builtin.copy:
    src: compose.yaml
    dest: /opt/rooksaga/compose.yaml
    mode: "0640"

- name: The sign-in
  ansible.builtin.copy:
    dest: /opt/rooksaga/.env
    mode: "0600"
    content: |
      TZ=Europe/Berlin
      AUTH_PLUGIN=oidc
      OIDC_ORIGIN=https://rooksaga.example.org
      OIDC_ISSUER=https://login.example.org/application/o/rooksaga/
      OIDC_CLIENT_ID={{ rooksaga_client_id }}
      OIDC_CLIENT_SECRET={{ rooksaga_client_secret }}
      OIDC_ADMIN_GROUP=rooksaga-admins
  no_log: true

- name: Start it
  community.docker.docker_compose_v2:
    project_src: /opt/rooksaga
```

## 4. Nobody signs in, for a demo

An installation with invented records can be open to everybody. Put this into a file named `.env` beside `compose.yaml`:

    AUTH_PLUGIN=demo

There is no sign-in page and no account then. Whoever opens the address is inside at once, reads what a reader reads, and cannot change anything. Whoever reaches the address can read all of it, so never use it for real records.

The records come from a program on the server, or from a time before with another sign-in: fill it with way 1 or 2 and change this one line afterwards. If you want to look through the pages of an administrator once, `bash emergency.sh` on the server opens them for an hour. RESTORE.md has the steps.

**To end the demo,** change the line to the sign-in that you want, `AUTH_PLUGIN=local` or `AUTH_PLUGIN=oidc` with its values, then `docker compose up -d`. The sign-in page is back at once, and the records stay. An account that was there before the demo works again with its password. If there was none, the page asks for the code from the log, so only somebody who controls the server can make one. Nobody can end or begin a demo in the browser.

A backup of such an installation does not carry this along. Restored elsewhere it asks for an account.

## Update

    docker compose pull
    docker compose up -d

If the new version has to convert the database, it makes a copy of it first. This is a second database beside the first one, so there has to be space for it. The last three copies stay. If there is no space, or if a step does not work, nothing is changed. `docker compose logs migrate` then says what happened.

A copy is no backup: it lies on the same disk. Rooksaga makes backups under Settings, Backup.

### Go back to the version before

1. Write the image of the version before into `.env`, for example `ROOKSAGA_IMAGE=ghcr.io/rooksaga/rooksaga:0.3.0`.
2. Run `docker compose up -d`.

Most new versions only add something to the database. Then the version before runs again, and everything is there, also what you wrote after the update. This works from version 0.3.2 on.

If a version changed what was there before, the older one does not start, and `docker compose logs migrate` says so. Then go back to the copy from before the update. **What you wrote after the update is not in it.**

    docker compose stop app
    docker compose run --rm migrate python copies.py

This lists the copies and changes nothing. Take the one that you want:

    docker compose run --rm migrate python copies.py copy_20270104_201500
    docker compose up -d

Nothing is deleted on the way back. What was the database until then is a copy now, and the same command brings it back.

## Settings

All of them are optional and stand in `.env`.

| Setting | Without it |
|---|---|
| `ROOKSAGA_PORT` | `8080`. Write `127.0.0.1:8080` if only a proxy on the same server should reach it. |
| `ROOKSAGA_IMAGE` | The newest version. Write a certain one here if you want to stay with it, for example `ghcr.io/rooksaga/rooksaga:0.4.0`. `0.4` stays with that line and still gets its corrections. |
| `ROOKSAGA_DOMAIN` | Only with `compose.https.yaml`: the name under which people open Rooksaga. |
| `TZ` | `UTC`. The time zone for everything that happens at night, such as `Europe/Berlin`. |

## Addresses

Rooksaga runs in a container with a small network of its own. It reaches your other machines through the server, and they see the address of the server.

If a tool does not answer, open it in the App Store and press the button under **Can Rooksaga reach it?**. It tries the name, the port and the answer, one after the other, and says which one does not work and what to do.

- For a tool on the same server, enter the address of the server and not `localhost`. Inside the container `localhost` is the container itself.
- Names that end in `.local` do not work in a container. Use the address, or a name from your DNS server.
- If a firewall is in between, allow the address of the server.
- If your network at home uses the same addresses as the one Docker chose, add this at the end of `compose.yaml` with a range that you do not use:

      networks:
        default:
          ipam:
            config:
              - subnet: 10.213.0.0/24

## Good to know

- **Forgot the password?** `docker compose exec app python local_accounts.py` sets a new one.
- **Backup:** Settings, Backup in Rooksaga. A new installation can bring it back on its first page, see [RESTORE.md](../RESTORE.md).
- **Stop:** `docker compose down` keeps everything. `docker compose down -v` deletes everything Rooksaga knows.

## Remove Rooksaga

1. Make a backup first if you may want it back: Settings, Backup.
2. `docker compose down -v` stops Rooksaga and deletes everything it knows, the certificates of Caddy too.
3. Delete the folder with `compose.yaml` and `.env`.
4. Take away what you gave Rooksaga elsewhere: the keys and users in your tools, and the application in your access provider.

Nothing else was changed on your server.
