"""What a page of Rooksaga may load and run. A browser refuses everything else, also a script that somebody got into a text.

Only files from here run, and the few lines that stand in the pages themselves. Those are named by their checksum, which is
worked out from the files at the start, so nobody has to keep a list. No page may be shown inside another one."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re

import door

HERE = Path(__file__).parent
PAGES = ("dashboard.html","read.html")


def sums(text, tag):
    """The checksum of each part that stands in the page itself."""
    return [f"'sha256-{b64encode(sha256(found.encode()).digest()).decode()}'" for found in
            re.findall(rf"<{tag}(?![^>]*\ssrc=)[^>]*>(.*?)</{tag}>",text,re.S) if found]


def policy():
    scripts = [s for name in PAGES for s in sums((HERE/name).read_bytes().decode(),"script")]
    return "; ".join(("default-src 'none'","script-src 'self' "+" ".join(dict.fromkeys(scripts)),"style-src 'self' "+" ".join(sums(door.PAGE,"style")),
                      # data: is a picture that somebody just chose for an article and that is not saved yet.
                      "img-src 'self' data:","font-src 'self'","connect-src 'self'","form-action 'self'","base-uri 'none'","frame-ancestors 'none'"))


POLICY = policy()
