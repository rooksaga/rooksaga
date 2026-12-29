# Default channel: private Actions artifact

The Mac downloads the successful develop push artifact and streams it to rootless Docker over SSH. A version between two releases reaches no registry. Only a release is there for everybody, see [A release for everybody](#a-release-for-everybody).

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

## A release for everybody

1. Merge the change that raises `RELEASE`, and wait until all checks of develop are green.
2. Put the tag on exactly this commit, `git tag v0.4.0 <commit>`, and push it. The tag has to say what `version.sh` says.

`release.yml` runs all checks on amd64 and arm64, builds the image for both and puts it on ghcr.io under three names: `0.4.0`, `0.4` and `latest`. A version is never written a second time. After that it looks whether somebody without an account can fetch it, and makes the release page on GitHub with the text from CHANGES.md and the two installation files.

The repository variable `ENABLE_GHCR` has to be `true`. The first image of a package starts as private. An owner of the organization changes that once on GitHub, in the settings of the package. Then run the last job again.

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
