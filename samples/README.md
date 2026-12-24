# Sample backups

One backup of each release, so that every later version proves that it can still bring it back. `check_restore.py` restores all of them in every build and compares the number of rows in each table.

Everything in them is invented. They were made by the checks of this project in an installation that was thrown away afterwards, never by an installation that somebody uses. They hold no passwords and no keys.

Before a new release, add one more:

1. Start an empty installation and run the checks in it, so that many tables have rows.
2. Settings, Backup: choose "Not encrypted, without passwords" and download the file.
3. Look for names, addresses and keys in it. Then put it here under the name that it has.

A sample is never changed or deleted.
