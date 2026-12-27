"""The first step of a new installation: makes the two passwords of the database, each in a folder of its own.

Nobody has to think of one, and nobody sees one. What is there already is never changed, because the database knows it."""
import os
import secrets
from pathlib import Path

HERE = Path("/var/lib/rooksaga-start")
NAMES = {"db":"db_password","app":"app_password"}


def make(here=HERE):
    made = []
    for folder, name in NAMES.items():
        path = here/folder/name
        if path.exists():
            continue
        new = path.with_suffix(".new")
        new.write_text(secrets.token_hex(32))
        # Only the containers that need this password have the folder at all. Each of them runs as another user.
        os.chmod(new,0o444)
        os.replace(new,path)
        made.append(name)
    return made


if __name__ == "__main__":
    print("The passwords of the database were made." if make() else "The passwords of the database are there.")
