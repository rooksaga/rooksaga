"""Invented log lines of a stargazing club. What is private never comes out, and what helps to find a fault does."""
import json
import unittest

from core.veil import hide, people

KEY = "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9v"
GONE = ("Hunter2","vega","Vega","Lyra","lyra",KEY,"203.0.113.9","2001:db8","02:00:00","4512345678","Letter","comets")
LINES = [
    "login failed password=Hunter2 for the dome", 'Passwort: Hunter2', "Authorization: Bearer "+KEY, "using api_key "+KEY, "Set-Cookie: sid=Hunter2; Path=/", "kodeord er Hunter2",
    "token: Hunter2", "X-Auth-Token=Hunter2", "DB_PASSWORD=Hunter2 not accepted", "Cannot connect to postgres://vega:Hunter2@db.example/club?x=Hunter2",
    "Mail to vega@club.example bounced", "Lost <vega.lyra@club.example>", "connection from 203.0.113.9 port 22 closed", "peer 2001:db8::12 is gone", "station 02:00:00:00:00:12 left",
    "Invalid user vega from 203.0.113.9", "user=vega is locked", 'account "Vega Lyra" was disabled', "username: vega", "login of vega failed", "sign-in for vega refused", "logged in as vega", "Signed in: vega", "files of user named vega", "user vega logged out", "client Lyra-phone left", 'device name="Vegas phone"',
    "Could not open /home/vega/Letter.txt", "cannot read /mnt/share/Vega/Letter.pdf", "missing '/srv/files/vega/Letter to Lyra.odt'", 'search for "comets near Lyra" failed', "call +45 12 34 56 78 failed", "number 004512345678 refused",
    "key "+KEY+" refused", "job 7f3c9a2b1d4e5f60718293a4 failed", "id 123e4567-e89b-12d3-a456-426614174000 is unknown for "+KEY,
    '203.0.113.9 - vega [22/Dec/2026:21:00:00 +0000] "GET /letters/Vega HTTP/1.1" 500 12', 'GET /people/vega HTTP/2.0', "ERROR: duplicate key\nDETAIL: Key (mail)=(vega@club.example) already exists.",
    "DETAIL: Key (name)=(Vega) already exists.", "STATEMENT: INSERT INTO people VALUES ('Vega')", "failed: select name from people where name=Vega", "-----BEGIN PRIVATE KEY----- "+KEY,
    json.dumps(dict(level="error",user="vega",remote="203.0.113.9",password="Hunter2",url="/letters/Vega",msg="Upload failed")), 'level=error user=vega ip=203.0.113.9 msg="Upload failed" key='+KEY,
    'Error {"user":"vega","password":"Hunter2"', 'Error {"user":"vega"} and more', "https://club.example/people/vega?token=Hunter2#Lyra did not answer", "\x1b[31mpassword\x1b[0m Hunter2", "pass\u200bword Hunter2 "+"for user vega", "ｐａｓｓｗｏｒｄ Hunter2",
    "value Hunter2 is not a valid password", '"lyra" is no password', "wrong password for vega",
]
KEPT = {
    "Connection to 192.0.2.7 refused":"Connection to [address] refused", "Connection to 10.1.2.3:5432 refused":"Connection to 10.1.2.3:5432 refused", "disk is full on /var/lib/club/images/2026":"disk is full on /var/lib/…",
    'relation "star_photo" does not exist':'relation "star_photo" does not exist', "Out of memory: killed process 4123 (python)":"Out of memory: killed process 4123 (python)", "21:54:00 backup finished with 3 errors":"21:54:00 backup finished with 3 errors",
    json.dumps(dict(level="error",msg="Upload failed",user="vega")):"Upload failed", 'ts=1 level=error user=vega msg="Upload failed" err="disk full"':"Upload failed · disk full", "user is not known":"user is not known",
    "https://club.example/people/vega did not answer":"https://club.example/… did not answer", "password authentication failed":"password [hidden]", "certificate expires in 12 days":"certificate expires in 12 days",
}


class Veil(unittest.TestCase):
    def test_private_things_never_come_out(self):
        for line in LINES:
            for text in (line,"Dec 22 21:00:00 dome app[12]: "+line,line.replace(" ","  ")):
                said = hide(text) or ""
                for word in GONE:
                    self.assertNotIn(word,said,(text,said))

    def test_people_who_are_known_here(self):
        known = people(["Vega Lyra","vega@club.example","Bo","42"])
        for line in ("vega entered Hunter2 as password","Good evening Vega Lyra","copied by_vega_today","LYRA asked twice"):
            self.assertNotRegex(hide(line,known) or "","(?i)vega|lyra|Hunter2")
        self.assertEqual(hide("The vegan menu about Bob",known),"The vegan menu about Bob"); self.assertIsNone(people([]))

    def test_what_helps_stays(self):
        for line,said in KEPT.items():
            self.assertEqual(hide(line),said)

    def test_nothing_useful_is_nothing(self):
        for line in ("","   ","12 34",json.dumps(dict(user="vega")),"[]","{}"):
            self.assertIsNone(hide(line),line)

    def test_long_and_hostile_lines_are_quick(self):
        import time
        for line in ("a"*100000,"/a"*50000,"user "*20000,"=:"*40000,'"'*50000,"1:"*40000,"a@"*40000,"{"*50000,"a="*40000,"insert into "*9000,"select "*9000,"1.1.1."*9000,"-"*90000,"x.y-"*20000):
            begun = time.monotonic(); said = hide(line); self.assertLess(time.monotonic()-begun,.5,line[:20])
            self.assertLessEqual(len(said or ""),241)


if __name__ == "__main__":
    unittest.main()
