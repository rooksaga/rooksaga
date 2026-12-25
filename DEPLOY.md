# Default channel: private Actions artifact

The Mac downloads the successful develop push artifact and streams it to rootless Docker over SSH. GHCR is opt-in via ENABLE_GHCR=true after package write access is available. Use only one channel. Do not enable the VM timer with the Mac channel.

For initial enrolment follow DEVELOPMENT.md first, including verified backup and schema upgrade to 004 using this checkout. Confirm the original Compose project name, app and db, existing environment and access controls. Place update-dev.sh and compose.release.yaml in /opt/rooksaga. Keep mac-sync.sh on the Mac. Requires an amd64 VM, existing gh login with Actions read access, noninteractive SSH and a verified host key. Protect develop before enabling automation. Changes to trusted code can execute on this host.

Run bash mac-sync.sh once from the Mac. Verify the About footer. If your server or its folder has another name, put ROOKSAGA_HOST and ROOKSAGA_FOLDER in the file settings in ~/Library/Application Support/Rooksaga. To automate run the included LaunchAgent with bash install-sync.sh (every five minutes while logged in). Pause with launchctl bootout "gui/$(id -u)/com.rooksaga.sync". Keep the Mac online with the SSH key available. The artifact expires after seven days. The local last marker skips previously installed revisions. Pause before rollback. For the gated development artifact channel, install the current update-dev.sh on the VM. Each eligible build compares the database history to the incoming image. New consecutive migrations must begin with the exact comment `-- development-additive`. Only mark backward-compatible additions after review. This convention requires trusted reviewers. It does not parse SQL.

Under the update lock the updater saves a private dump in .migration-backups, restores it into an isolated PostgreSQL container, compares data and rehearses the incoming migration. A failure stops deployment. If writes coincided with the dump, run again when quiet. Ensure space for backups and the in-memory rehearsal database. Preserve private backups off-host and review retention manually. The dump excludes deployment settings and the credential volume. Application rollback leaves additive schema changes in place. Incompatible upgrades require manual review.

# Releases, and the way back

`RELEASE` holds the first two numbers of the version. The merge that changes it becomes a release that ends in .0, such as 0.1.0. Every later merge counts on: 0.1.1, 0.1.2. `version.sh` works this out.

The updater keeps each release on the server, as the image `release-0.1.0`, and the clean-up leaves it alone. `mac-sync.sh` keeps a second copy under ~/Library/Application Support/Rooksaga/releases.

To go back, copy `step-back.sh` into the folder of the installation:

    bash step-back.sh          # lists the kept releases
    bash step-back.sh 0.1.0    # runs that one

Every record stays, also what was written after the update. What only the newer version knows is kept in the database and shown again when a newer version runs. If a step in between did more than add, the script stops and changes nothing. Then restore a backup that the older release made, see [RESTORE.md](RESTORE.md).

An updater that follows every version brings the newest one again with the next merge. Stop it first if you want to stay.

`check_step_back.sh` does all this in every build: it installs the last release, fills it, updates it to the new version and goes back.

Before a release: raise the number in `RELEASE`, add a sample backup, see [samples](samples/README.md), and say in [CHANGES.md](CHANGES.md) what is new.

# Releases only, and more than one server

A server that people rely on every day should get finished releases and nothing in between. The computer that runs `mac-sync.sh` can look after several servers, each under a short name. For one called `club`, write a file `settings` into ~/Library/Application Support/Rooksaga/servers/club:

    ROOKSAGA_HOST=club-server
    ROOKSAGA_FOLDER=/opt/rooksaga
    ROOKSAGA_FOLLOW=releases

Then try it once, and let it run every five minutes:

    bash mac-sync.sh club
    bash install-sync.sh club

Without `ROOKSAGA_FOLLOW` a server gets every version, like the first one. With `releases` it gets the newest version that ends in .0. The updater never takes a server back: one that runs a newer version than the last release stays there and says so, until a newer release exists.

A release is stored in ~/Library/Application Support/Rooksaga/releases when it is fetched. GitHub deletes a build after seven days. If nobody fetched it by then, run the build again; the updater names the command.

A repair for such a server is a release of its own. `check_sync.sh` tries all of this in every build, with pretended servers.

# Place for the main key

Rooksaga encrypts the keys of connected apps with a main key that lies in a volume of its own. An installation from before does not have it. Update the application first, then add two lines to compose.release.yaml, `- app_key:/var/lib/rooksaga-key` under the volumes of the app and `app_key:` in the list of volumes at the end, and recreate the app. Five minutes later the App Store says that the keys are encrypted. From then on an earlier version cannot read them, so do not go back behind this one.

Leave the volume app_key out of every backup that holds app_private.

# Smaller rights and passwords from files

The application cannot change its own program files, has no special right of the system and cannot get one. The passwords of the database come from files, because every program in a container can read its environment. check_rights.sh starts the installation file and tries all of this.

An installation from before moves over by hand, once. Update the application first, then make a verified backup of the database. In the folder of the installation, copy the new compose.release.yaml beside the old one, and then:

    cp -p compose.release.yaml compose.before-rights.yaml
    mkdir -m 700 secrets
    sed -n 's/^DB_PASSWORD=//p' .env | tr -d '\n' > secrets/db_password
    sed -n 's/^APP_DB_PASSWORD=//p' .env | tr -d '\n' > secrets/app_password
    chmod 444 secrets/db_password secrets/app_password
    mv compose.new.yaml compose.release.yaml
    docker compose -f compose.release.yaml up -d --no-build --pull never

The folder can be opened by its owner only, the files in it are readable because the programs in the containers have users of their own. ROOKSAGA_IMAGE has to name the image that runs now. The way back is the old file: move it back and run the last line again. When everything works, take the two passwords out of .env. After that the way back needs them there again.

# Optional registry channel

Only pushes to develop publish the tested Linux amd64 application image. The sha tag identifies the build. The moving develop tag advances only after tests pass. Verify the GHCR package is private. Treat develop write access as deployment authority. Protect it before enabling polling.

## One-time VM enrolment

Use the existing rootless Compose directory and project name. Do not copy .env from a checkout. Require an existing verified database backup. Follow DEVELOPMENT.md to add APP_DB_PASSWORD if upgrading the original preview. Keep the existing authentication gate. Do not change the SSO mode during deployment. Set account roles before upgrading from a version without them, as described in SSO.md. Configure GHCR read-only credentials in the development user's Docker credential store privately. Do not put credentials in the repository or service files.

Copy compose.release.yaml, update-dev.sh and the two unit files to /opt/rooksaga. On the existing dedicated development stack, verify the db container ID matches before starting. Ensure the actual project has the original records volume. Stop if anything differs.

    cd /opt/rooksaga
    export ROOKSAGA_IMAGE=ghcr.io/rooksaga/rooksaga:sha-REPLACE_WITH_TESTED_COMMIT
    docker compose -f compose.release.yaml config --quiet
    docker compose -f compose.release.yaml ps
    docker pull "$ROOKSAGA_IMAGE"
    docker compose -f compose.release.yaml run --rm --no-deps migrate
    docker compose -f compose.release.yaml up -d --no-deps app
    curl -fsS http://127.0.0.1:8080/ready
    bash update-dev.sh

Check the authenticated About footer and existing data. The first upgrade is manual. For unattended polling verify user lingering, the rootless socket, flock, curl and the user service environment. Run as the development user.

    mkdir -p ~/.config/systemd/user
    cp rooksaga-update.{service,timer} ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user start rooksaga-update.service
    systemctl --user enable --now rooksaga-update.timer
    journalctl --user -u rooksaga-update.service -n 20

The timer replaces only the app. It checks SQL files and schema version and attempts rollback on readiness failure. Future schema, environment or Compose changes require manual review and updated deployment files. The readiness check does not exercise external SSO. To pause, disable the timer with systemctl --user disable --now rooksaga-update.timer and wait for any active service. To revert a compatible build, set ROOKSAGA_IMAGE to the previous tested sha tag and repeat the app-only step. Never remove the database volume.
