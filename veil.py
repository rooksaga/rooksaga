"""What must not be seen in a log line: passwords and keys, and what says something about a person.

Of structured lines only the message is used. Of the rest, what looks private is taken out, and a doubtful line is left out
completely. Too much is hidden rather than too little. A name without any sign that it is one is only recognized if the
people in the directory have it."""
from ipaddress import ip_address, ip_network
import json
import re
import unicodedata

LONGEST = 240
HIDDEN = "[hidden]"
# After one of these words, the rest of the line is not shown.
SECRET = re.compile(r"(?i)(?:passw(?:or)?d|passwort|passphrase|passcode|kodeord|adgangskode|pwd|secret|token|api[-_ ]?key|authori[sz]ation|credential|"
                    r"cookie|session|bearer|signature|otp|private[-_ ]?key|access[-_ ]?key|client[-_ ]?key)")
# One line per visit or one that repeats what somebody entered.
VISIT = re.compile(r"\"?\b(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|PROPFIND|REPORT|MKCOL)\s+\S+(?:\s+HTTP/|\s*\")|\bHTTP/[123](?:\.\d)?\"")
ENTERED = re.compile(r"\b(?:STATEMENT|DETAIL|CONTEXT|PARAMETERS|QUERY|SQL)\s*:|(?i:\b(?:insert\s+into|update\s+\S+\s+set|select\s.+\sfrom|delete\s+from)\b)")
SAYS = ("msg","message","error","err","reason")
PAIR = re.compile(r"(?:^|\s)([A-Za-z_][\w.-]*)=(\"(?:[^\"\\]|\\.)*\"|\S*)")
WEB = re.compile(r"\b([a-zA-Z][a-zA-Z0-9+.-]*)://(?:[^\s/@]*@)?([^\s/?#\"'<>]+)([^\s\"'<>]*)")
MAIL = re.compile(r"[^\s@<>\"'(=:]+@[^\s@<>\"')]+")
WHO = re.compile(r"(?i)\b(users?|user[-_ ]?name|user[-_ ]?id|login|logon|logged[- ]in|log[- ]in|sign(?:ed)?[- ]?in|account|uid|client|customer|member|recipient|sender|rcpt|owner|author|subject|benutzer|bruger|konto|display[-_ ]?name|full[-_ ]?name|name|device|hostname|ssid)"
                 r"(\s*[=:]\s*|\s+(?:(?:of|for|by|from|as|named|called)\s+)?)(\"[^\"]*\"|'[^']*'|\S+)")
# Words that often follow and are no name.
PLAIN = frozenset("is was not has had have does did can cannot could should will would with without from for to of in on and or at by the a an failed error unknown invalid missing disabled exists does are agent id name".split())
QUOTED = re.compile(r"\"([^\"]*)\"|'([^']*)'|“([^”]*)”|`([^`]*)`")
PLACE = re.compile(r"(?<![\w/.])/(?:[^\s/:,;\"'()\[\]]+/)*[^\s/:,;\"'()\[\]]*")
PRIVATE_PLACES = {"home","users","mnt","media","data","files","volume","volumes","share","shares","root"}
FOUR = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w]|\.\d)")
SIX = re.compile(r"(?<![\w:.])[0-9A-Fa-f:]*:[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*(?:%\w+)?(?![\w:])")
CARD = re.compile(r"(?i)\b[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5,7}\b")
NUMBER = re.compile(r"\+\d[\d ()/-]{6,}\d|\b\d(?:[ -]?\d){8,}\b")
RANDOM = re.compile(r"(?<![\w])(?=[\w+/=.~-]*\d)(?=[\w+/=.~-]*[A-Za-z])[\w+/=.~-]{16,}|[A-Za-z0-9+/_=-]{32,}")


def words(line):
    """The sentence of a structured line, the line itself, or None if there is none."""
    start = line.find("{")
    if start >= 0:
        try:
            data = json.loads(line[start:])
        except ValueError:
            # Not readable as a whole. What comes before it is a sentence, what is in it may be anything.
            return line[:start]+HIDDEN if line[:start].strip() else None
        if isinstance(data,dict):
            low = {str(k).casefold():v for k,v in data.items()}
            said = [low[k] for k in SAYS if isinstance(low.get(k),str) and low[k].strip()]
            return " · ".join(dict.fromkeys(said)) or None
    pairs = PAIR.findall(line)
    if len(pairs) >= 3:
        found = {k.casefold():v.strip('"').replace('\\"','"') for k,v in pairs}
        return " · ".join(dict.fromkeys(found[k] for k in SAYS if found.get(k))) or None
    return line


def address(m):
    try:
        ip = ip_address(m[0].split("%")[0].rstrip("."))
    except ValueError:
        return m[0]
    own = ip.version == 4 and any(ip in n for n in OWN)
    return m[0] if own else "[address]"


OWN = [ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","127.0.0.0/8")]


def place(m):
    parts = [p for p in m[0].split("/") if p]
    if len(parts) < 2:
        return m[0] if not parts or parts[0].casefold() in PRIVATE_PLACES or re.fullmatch(r"[a-z]{1,12}",parts[0]) else "/…"
    return "/"+parts[0]+"/…" if parts[0].casefold() in PRIVATE_PLACES else "/"+"/".join(parts[:2] if re.fullmatch(r"[\w.-]{1,24}",parts[1]) else parts[:1])+("/…" if len(parts) > 2 else "")


def people(names):
    """One rule for the names of all people that are known here, also for a part of a name."""
    parts = {p.casefold() for n in names for p in [n,*re.split(r"[^\w]+",n)] if len(p) >= 3 and re.search(r"[^\W\d_]",p)}
    return re.compile(r"(?i)(?<![^\W_])(?:"+"|".join(re.escape(p) for p in sorted(parts,key=len,reverse=True))+r")(?![^\W_])") if parts else None


HOSTNAME = re.compile(r"(?i)(?<![\w@/.-])(?:[a-z0-9_-]+\.)+[a-z][a-z0-9-]*[a-z](?![\w-])")
# These look like the name of a host and are none.
FILES = re.compile(r"(?i)\.(?:service|scope|timer|socket|mount|slice|target|path|py|js|ts|go|rs|c|h|php|rb|sh|so|conf|cfg|ini|json|ya?ml|toml|xml|log|sock|pid|db|sql|txt|html?)$")


def machines(names):
    parts = {n.casefold() for n in names if len(n) >= 3}
    return re.compile(r"(?i)(?<![^\W_])(?:"+"|".join(re.escape(p) for p in sorted(parts,key=len,reverse=True))+r")(?![^\W_])") if parts else None


def outside(text, own=None):
    """A line that hide() allowed, for somebody outside: also without own addresses, hosts and names of machines."""
    text = WEB.sub(lambda m:f"{m[1]}://[address]",text)
    text = FOUR.sub("[address]",SIX.sub(lambda m:"[address]" if len(m[0]) > 4 and not re.fullmatch(r"[\d:]{5,8}",m[0]) else m[0],text))
    text = HOSTNAME.sub(lambda m:m[0] if FILES.search(m[0]) else "[address]",text)
    return own.sub("[machine]",text) if own else text


def hide(text, known=None):
    """The part of a log line that may be shown, or None. known comes from people()."""
    text = str(text)[:4000]
    if "PRIVATE KEY" in text or "-----BEGIN" in text:
        return None
    # Colours and other control characters say nothing.
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]","",text)
    # Invisible ones could hide a word from the rules, and so could other forms of a letter.
    text = "".join(c for c in unicodedata.normalize("NFKC",text) if unicodedata.category(c) != "Cf")
    line = next((l for l in text.splitlines() if l.strip()),"")
    line = " ".join((words(re.sub(r"[\x00-\x1f\x7f]"," ",line)) or "")[:1000].split())
    if not line or VISIT.search(line):
        return None
    for stop in (ENTERED,SECRET):
        cut = stop.search(line)
        if cut:
            if stop is SECRET:
                # The secret can also stand before the word. So nothing in quotes and nothing with a digit is shown.
                line = QUOTED.sub(HIDDEN,line[:cut.end()])
                line = " ".join(p if not re.search(r"\d",p) or re.fullmatch(r"[\d:.,T+Z/-]+",p) else HIDDEN for p in line.split())+" "+HIDDEN
            else:
                line = line[:cut.start()]+HIDDEN
    line = WEB.sub(lambda m:f"{m[1]}://{m[2]}"+("/…" if len(m[3]) > 1 else ""),line)
    line = MAIL.sub("[mail]",line)
    line = CARD.sub("[device]",line)
    line = FOUR.sub(address,SIX.sub(address,line))
    line = WHO.sub(lambda m:m[0] if not re.search("[=:]",m[2]) and m[3].strip(".,;:").casefold() in PLAIN or m[3].startswith("[") else m[1]+m[2]+HIDDEN,line)
    line = QUOTED.sub(lambda m:m[0] if re.fullmatch(r"[a-z_][a-z0-9_.:-]{0,40}",next((g for g in m.groups() if g is not None),"")) else HIDDEN,line)
    # An address of a page was shortened above and is no place on a disk.
    line = "".join(p if p.startswith(("http","ws")) else PLACE.sub(place,p) for p in re.split(r"(\b[a-z]+://\S+)",line))
    if known:
        line = known.sub("[name]",line)
    line = NUMBER.sub("[number]",line)
    line = "".join(p if "://" in p else RANDOM.sub(HIDDEN,p) for p in re.split(r"(\b[a-z]+://[^\s…]+)",line))
    line = " ".join(line.split())
    # The last look: whatever still looks like an address of a person or a key means that the line is not shown.
    if re.search(r"\w@\w",line) or not re.search(r"[^\W\d_]{3}",line.replace(HIDDEN,"")):
        return None
    return line[:LONGEST]+("…" if len(line) > LONGEST else "")
