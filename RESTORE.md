# Restore Rooksaga from a backup

You need three things: the file `rooksaga-VERSION-DATE.tar.age`, your recovery key, and a machine with Docker Compose.

## In the browser

With the one file from [install/](install/README.md) you need no command. Start the new installation, open it by https and choose **Restore a backup** on its first page. It asks for the code from the log, the file and the recovery key. Rooksaga brings everything back, starts again and opens. If something is wrong, it says what, and nothing is changed.

What stands in the backup about the sign-in counts then, unless `.env` says something else. If the address of Rooksaga changed, write the new one as `OIDC_ORIGIN` into `.env`, start again with `docker compose up -d`, and change it at your access provider too.

The page is there only as long as the installation is empty. It refuses a backup that is older than a major change. For those, and for an installation with `compose.release.yaml`, take the steps below.

## 1. Choose the version

The name of the file says which version made it. Install this version or a newer one. An older backup is converted while it is restored. A newer backup is refused by an older Rooksaga, and the message names the version.

## 2. Prepare an empty installation

**With the one file from [install/](install/README.md):** put `compose.yaml`, `restore.sh` and `emergency.sh` into an empty folder. There is nothing else to prepare, so go on with step 3. An account with a password is in no backup: after the start, the setup page asks for a new one.

**With `compose.release.yaml`:** copy it, `restore.sh` and `emergency.sh` into an empty folder. Make new passwords for the database. The old ones are not needed.

    mkdir -m 700 secrets
    openssl rand -hex 32 | tr -d '\n' > secrets/db_password
    openssl rand -hex 32 | tr -d '\n' > secrets/app_password
    chmod 444 secrets/db_password secrets/app_password
    echo 'ROOKSAGA_IMAGE=the image of this version' > .env

Do not start the application yet. The database has to be empty.

## 3. Restore

    bash restore.sh /path/to/rooksaga-VERSION-DATE.tar.age

It asks for the recovery key, puts everything back and compares the rows with what the backup says. If something is wrong, it changes nothing in the database and says why.

## 4. Start and look

    docker compose -f compose.release.yaml up -d --no-build

With the one file it is `docker compose up -d`. Sign in, open an article with a picture, and check one connected app under Settings, App Store. If the address of Rooksaga changed, change `OIDC_ORIGIN` in `.env` and the address at your access provider.

## A backup without encryption

If the name ends with `-not-encrypted-with-passwords.tar.gz`, it needs no key and brings everything back. If it ends with `-not-encrypted.tar.gz`, it needs no key either, but it holds no main key, no keys of connected apps and no secrets of the sign-in. The restore says so. Rooksaga starts all the same and lets nobody in. Open emergency access, set up the sign-in, and connect the apps again.

## If nobody can sign in

This happens after a restore without passwords, and also when the sign-in service was on the machine that broke. On the server, in the folder of the installation:

    bash emergency.sh

It shows a code for one use in the next 15 minutes. Open the address of Rooksaga with `/emergency` at the end and enter the code. This browser is an administrator for one hour.

Without https, or if a proxy in front asks for a sign-in of its own, open Rooksaga on the server itself. From your computer this goes through SSH: `ssh -L 8080:127.0.0.1:8080 you@server`, then `http://localhost:8080/emergency`.

Then repair the sign-in:

- **With an access provider:** Settings, App Store, the sign-in app. Enter the settings, and give Rooksaga a new secret at the provider. Set `AUTH_PLUGIN=oidc` in `.env` and start Rooksaga again.
- **With local accounts:** write `AUTH_PLUGIN=basic` and `ACCOUNTS` into `.env`. SSO.md shows how they look. Then start Rooksaga again.

Sign in the usual way and close emergency access with `bash emergency.sh end`. For seven days every administrator sees that it was used.

## About the main key

A new installation would make a main key of its own, and that one cannot open the keys of your connected apps. So the backup brings the old main key along, and the restore puts it in place before the first start. This is also why the application must not run before the restore.

If somebody else may have the old machine, change the main key afterwards under Settings, App Store, and make new keys at the connected apps.

## The automatic backup

It is off after a restore, because the old installation and the new one must not write to the same place. Open Settings, Backup, look at the target and turn it on. If the restore had no passwords, enter the one of the share again.

To fetch a file from the share, you need no Rooksaga. The names start with `rooksaga-` and hold the version and the day.

## Only read what is inside

The file has the open format age, so it opens without Rooksaga:

    age -d -i rooksaga-recovery-key.txt rooksaga-VERSION-DATE.tar.age | tar x

The tables are text files. The private files stay encrypted with the main key, which lies in the folder `key`. So delete everything again when you are done.

## If the backup is older than a major change

Database steps that only add something can always be taken later. Before a step that does more, the last version is kept for good, and `bridges.json` names it with its checksum. There is none so far.

You do not have to do anything about it. If your backup is older than such a version, `restore.sh` says so and fetches the kept one. That version puts the backup into a database of its own, without a network, and makes a newer backup out of it. Then the present version goes on. The kept version never runs as the application, and it is gone afterwards. Your backup file stays as it is.

If a step cannot convert your data, the message names the step, and nothing is changed. Report it with the name of the step. The message holds nothing from your data.
