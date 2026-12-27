"""What a device says about itself by SNMP. One connection is one device, and only its address is asked.

Two questions exist here, and both only read: single values, and the next lines of a table. A maker that keeps its model
or serial number in a place of its own is a line in makers.json, not code."""
import asyncio
from ipaddress import IPv4Address
import json
from pathlib import Path
import re
import socket

from apps.saved import Saved, Told

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
MAKERS = json.loads(Path(__file__).with_name("makers.json").read_text())
RULES = manifest["discovery"]
LEADS = ("maker","model","serial","software","version")
LABEL, THING = "SNMP", "device"
WRONG = "Check the address, the short name and the sign-in. Passwords for version 3 have at least 8 characters."
REMOVED = "Remove the user in the device if nobody else needs it."
# Each connection knows exactly one device, so it is asked only about the CI that was confirmed for it.
WIDE, ONE = False, True

saved = Saved("snmp","SNMP_PRIVATE_DIR")
key_path, ready, connections, config = saved.key_path, saved.ready, saved.connections, saved.config
conflict, save_key, pause, forget = saved.conflict, saved.save_key, saved.pause, saved.forget

SYSTEM = "1.3.6.1.2.1.1."
WHO, SINCE, NAME, PLACE, LAYERS = SYSTEM+"2.0", SYSTEM+"3.0", SYSTEM+"5.0", SYSTEM+"6.0", SYSTEM+"7.0"
STARTED = "1.3.6.1.2.1.25.1.1.0"
BRIDGE = "1.3.6.1.2.1.17.1.1.0"
# Common standards: a chassis, a printer, a power supply with a battery.
PARTS = "1.3.6.1.2.1.47.1.1.1.1."
CHASSIS = dict(version=PARTS+"10.1",serial=PARTS+"11.1",maker=PARTS+"12.1",model=PARTS+"13.1")
PRINTER = dict(serial="1.3.6.1.2.1.43.5.1.1.17.1",model="1.3.6.1.2.1.25.3.2.1.3.1")
BATTERY = dict(maker="1.3.6.1.2.1.33.1.1.1.0",model="1.3.6.1.2.1.33.1.1.2.0",version="1.3.6.1.2.1.33.1.1.3.0")
PORTS = "1.3.6.1.2.1.2.2.1."
KIND, CARD, STATE = PORTS+"3", PORTS+"6", PORTS+"8"
OWN = [{k:v for k,v in row.items() if k in ("model","serial","version","newer")} for row in MAKERS["own"]]
# Everything this app can ask for.
NUMBERS = {WHO,SINCE,NAME,PLACE,LAYERS,STARTED,BRIDGE,KIND,CARD,STATE,*(n for row in (CHASSIS,PRINTER,BATTERY,*OWN) for n in row.values())}
TABLES = (KIND,CARD,STATE)
ETHERNET, UP, SWITCHES, MOST, CARDS = 6, 1, 2, 2000, 8

# Asked over UDP, where a closed way looks like silence.
UDP = 161
SILENT = ("The device does not answer. Check the address, that SNMP is switched on in the device, and that a firewall lets UDP port 161 through.")
SILENT_2 = SILENT+" With version 2 a wrong password looks the same."
REFUSED = ("The device refused the sign-in. Check the user name and both passwords, and that the device uses SHA and AES for this user. "
           "MD5 and DES are not safe any more and are not supported.")


class Silent(Told):
    """The device said nothing at all."""


def validate(values):
    address, alias = values["endpoint"].strip(), values["cluster"].strip().lower()
    version, user, secret, privacy = values["version"], values.get("user","").strip(), values["secret"], values.get("privacy","")
    if (not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252})(?::[0-9]{1,5})?",address) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}",alias)
            or version not in ("3","2") or not 1 <= len(secret) <= 128 or len(privacy) > 128 or any(ord(c) < 32 for c in secret+privacy)):
        raise ValueError()
    if int(address.partition(":")[2] or 161) not in range(1,65536):
        raise ValueError()
    if version == "3" and (not 1 <= len(user) <= 32 or len(secret) < 8 or privacy and len(privacy) < 8):
        raise ValueError()
    return dict(endpoint=address,cluster=alias,version=version,user=user if version == "3" else "",secret=secret,privacy=(privacy or secret) if version == "3" else "",ways=None)


def place(settings):
    """The one address that is asked."""
    name, _, port = settings["endpoint"].partition(":")
    try:
        at = socket.getaddrinfo(name,int(port or 161),socket.AF_INET,socket.SOCK_DGRAM)[0][4]
    except OSError:
        raise Told("The name of the device leads to no address. Check it, or enter the IP address.") from None
    ip = IPv4Address(at[0])
    if ip.is_multicast or ip.is_unspecified or ip == IPv4Address("255.255.255.255"):
        raise Told("This address does not belong to a single device.")
    return at


def text(value):
    """Words of a device, or nothing. Some fill unused places with zeros or signs that nobody can read."""
    try:
        words = bytes(value).decode("utf-8","replace") if value is not None else ""
    except (TypeError,ValueError):
        return ""
    return " ".join("".join(c if c.isprintable() else " " for c in words.rstrip("\0")).replace("\ufffd","").split()).strip('"')[:255]


def number(value):
    try:
        return int(value)
    except (TypeError,ValueError):
        return None


def card(value):
    """A MAC address that a maker gave to a card. Made-up ones belong to bridges and containers inside the device."""
    try:
        raw = bytes(value)
    except (TypeError,ValueError):
        return ""
    return raw.hex(":") if len(raw) == 6 and any(raw) and not raw[0] & 3 else ""


class Device:
    """One conversation with one device."""
    def __init__(self, settings, at, patience, again):
        self.settings, self.at, self.patience, self.again = settings, at, patience, again

    async def __aenter__(self):
        self.engine = None
        try:
            await self.sign_in()
        except BaseException:
            await self.__aexit__()
            raise
        return self

    async def __aexit__(self, *_):
        if self.engine:
            self.engine.close_dispatcher()

    async def start(self, who):
        """Each try starts anew, so that nothing of a refused one is remembered."""
        from pysnmp.hlapi.v3arch.asyncio import SnmpEngine, UdpTransportTarget
        await self.__aexit__()
        self.who, self.engine = who, SnmpEngine()
        self.target = await UdpTransportTarget.create(self.at,timeout=self.patience,retries=self.again)
        await self.get(WHO)

    async def sign_in(self):
        from pysnmp.hlapi.v3arch import asyncio as snmp
        s = self.settings
        if s["version"] == "2":
            return await self.start(snmp.CommunityData(s["secret"],mpModel=1))
        checks = dict(sha256=snmp.usmHMAC192SHA256AuthProtocol,sha1=snmp.usmHMACSHAAuthProtocol,sha512=snmp.usmHMAC384SHA512AuthProtocol,
                      sha384=snmp.usmHMAC256SHA384AuthProtocol,sha224=snmp.usmHMAC128SHA224AuthProtocol)
        locks = dict(aes128=snmp.usmAesCfb128Protocol,aes256=snmp.usmAesBlumenthalCfb256Protocol,aes256c=snmp.usmAesCfb256Protocol)
        ways = [(c,l) for c in checks for l in locks]
        known = tuple(s.get("ways") or ())
        # Which method a device uses is a question that nobody can answer. So the safe ones are tried, and the right one is kept.
        # Some devices keep silent instead of refusing. So silence ends the search only if the method is known, or after three.
        wrong, quiet, refused = set(), 0, False
        for way in sorted(ways,key=lambda w:w != known):
            if way[0] in wrong:
                continue
            try:
                await self.start(snmp.UsmUserData(s["user"],s["secret"],s["privacy"],authProtocol=checks[way[0]],privProtocol=locks[way[1]]))
                s["ways"] = list(way)
                return
            except Silent:
                quiet += 1
                wrong.add(way[0])
                if known or quiet == 3:
                    break
            except Refused as exc:
                refused = True
                if exc.user:
                    break
                if exc.check:
                    wrong.add(way[0])
        raise Told(REFUSED) if refused else Silent(SILENT)

    def heard(self, problem, status):
        from pysnmp.proto import errind
        if problem:
            if isinstance(problem,errind.RequestTimedOut):
                raise Silent(SILENT_2 if self.settings["version"] == "2" else SILENT)
            raise Refused(problem)
        if status and int(status) not in (0,2):
            raise Told("The device answers, but this user may not read. Allow the user to read everything in the device.")

    async def get(self, *numbers):
        from pysnmp.hlapi.v3arch.asyncio import ContextData, ObjectIdentity, ObjectType, get_cmd
        assert NUMBERS.issuperset(numbers)
        said = {}
        for i in range(0,len(numbers),8):
            part = numbers[i:i+8]
            problem, status, _, rows = await get_cmd(self.engine,self.who,self.target,ContextData(),*(ObjectType(ObjectIdentity(n)) for n in part),lookupMib=False)
            self.heard(problem,status)
            said.update({str(n):v for n,v in rows if there(v)})
        return said

    async def tables(self):
        """Kind, MAC address and state of each network port."""
        from pysnmp.hlapi.v3arch.asyncio import ContextData, ObjectIdentity, ObjectType, bulk_cmd
        found, more = {t:{} for t in TABLES}, dict(zip(TABLES,TABLES))
        for _ in range(MOST//20):
            asked = list(more)
            problem, status, _, rows = await bulk_cmd(self.engine,self.who,self.target,ContextData(),0,20,*(ObjectType(ObjectIdentity(more[t])) for t in asked),lookupMib=False)
            self.heard(problem,status)
            if not rows:
                break
            ended = set()
            for i,(name,value) in enumerate(rows):
                table, name = asked[i%len(asked)], str(name)
                if table in ended:
                    continue
                if not name.startswith(table+".") or not there(value) or name[len(table)+1:] in found[table]:
                    ended.add(table)
                    continue
                found[table][name[len(table)+1:]] = value
                more[table] = name
            for table in ended:
                del more[table]
            if not more:
                break
        return found


class Refused(Told):
    def __init__(self, problem):
        from pysnmp.proto import errind
        super().__init__(REFUSED)
        self.user = isinstance(problem,(errind.UnknownUserName,errind.UnknownSecurityName))
        self.check = isinstance(problem,(errind.WrongDigest,errind.AuthenticationFailure))


def there(value):
    return type(value).__name__ not in ("NoSuchObject","NoSuchInstance","EndOfMibView","Null","NoneType")


def talk(settings, question, patience=2, again=1):
    at = place(settings)

    async def go():
        async with Device(settings,at,patience,again) as device:
            return await question(device)
    return at[0], asyncio.run(go())


def pick(said, numbers):
    return {k:t for k,n in numbers.items() if k != "newer" and (t := text(said.get(n)))}


async def about(device):
    return await device.get(WHO,NAME,PLACE,LAYERS,BRIDGE,*CHASSIS.values(),*PRINTER.values(),*BATTERY.values(),*(n for row in OWN for n in row.values())), await device.tables()


def understood(said):
    """Kind of record and what the device is, from its own place first and from the common standards after it."""
    who = re.match(r"1\.3\.6\.1\.4\.1\.(\d+)",str(said.get(WHO,"")))
    fields, kind = {}, ""
    for row,numbers in zip(MAKERS["own"],OWN):
        if (own := pick(said,numbers)).get("model"):
            fields, kind = dict(own,maker=row["maker"],**({"software":row["software"]} if row.get("software") else {})), row["kind"]
            break
    chassis, printer, battery = (pick(said,n) for n in (CHASSIS,PRINTER,BATTERY))
    if not kind and printer.get("serial"):
        fields, kind = printer, "Printer"
    if not kind and battery.get("model"):
        fields, kind = battery, "UPS"
    # Without a place of its own the parts list of the device is next. It never mixes two devices, so it only fills what is empty.
    if kind != "Printer":
        fields = {**chassis,**fields}
    fields = {"maker":MAKERS["numbers"].get(who[1],"") if who else "",**fields}
    if not kind and (number(said.get(LAYERS)) or 0) & SWITCHES:
        kind = "network"
    source = {"storage":"snmp_storage","network":"snmp_network"}.get(kind,"snmp_devices")
    if source == "snmp_devices" and kind:
        fields["device_kind"] = kind
    return source, {k:v for k,v in fields.items() if v}


def cards(said, tables, source):
    """The network cards. A switch has one for each port, so it is known by the one it uses as a whole."""
    if source == "snmp_network" and (own := card(said.get(BRIDGE))):
        return own
    real = {card(v) for i,v in tables[CARD].items() if number(tables[KIND].get(i)) == ETHERNET}-{""}
    return ", ".join(sorted(real)[:CARDS])


def discover(settings):
    from attributes import accept
    from discovery import digest
    alias = settings["cluster"]
    at, (said,tables) = talk(settings,about)
    source, fields = understood(said)
    fields = accept(RULES[source]["attributes"],dict(fields,address=at,mac=cards(said,tables,source),location=text(said.get(PLACE))))
    row = dict(ref=digest([LABEL,alias,"device"]),provider=LABEL,instance=alias,source=source,external=alias,name=text(said.get(NAME)) or alias,fields=fields)
    return [row], {"Devices":"1"}


def welcome(rows):
    """What a person sees right after connecting: what it understood, and what it did not."""
    row, got = rows[0], rows[0]["fields"]
    is_ = " ".join(got[k] for k in ("maker","model") if got.get(k))
    lacks = [w for k,w in (("maker","maker"),("model","model"),("serial","serial number")) if not got.get(k)]
    return (f"{row['instance']} connected. The device calls itself {row['name']}."+(f" It is: {is_}." if is_ else "")
            +(f" Not reported: {', '.join(lacks)}. You can enter that by hand." if lacks else "")+" Review it under Settings, App Store, Discovery.")


async def now(device):
    return await device.get(SINCE,STARTED,*(r["newer"] for r in OWN if "newer" in r)), await device.tables()


def live(settings, wanted):
    """How the device is, for the CI that a person confirmed for it. No other CI is said anything about."""
    from live import answer
    alias = settings["cluster"]
    mine = [key for key,want in wanted.items() if any(r[0] in RULES and r[1] == alias for r in want["records"])]
    if not mine:
        return {}
    try:
        _, (said,tables) = talk(settings,now,again=0)
    except Silent:
        return {key:answer("warning",says="Does not answer",silent=True,notes=["It can still be running. Perhaps only SNMP is switched off."]) for key in mine}
    ports = [i for i,kind in tables[KIND].items() if number(kind) == ETHERNET and card(tables[CARD].get(i))]
    notes = [f"{sum(number(tables[STATE].get(i)) == UP for i in ports)} of {len(ports)} network ports in use"] if ports else []
    if any(number(said.get(r["newer"])) == 1 for r in OWN if "newer" in r):
        notes.append("Newer firmware is available")
    # The start of the whole device where it says so. Otherwise that of its SNMP service.
    ticks = number(said.get(STARTED)) or number(said.get(SINCE))
    return {key:answer("working",says="Answers",readings=dict(uptime_seconds=ticks//100) if ticks else {},notes=notes) for key in mine}


def test_connection(settings):
    return saved.test(discover)
