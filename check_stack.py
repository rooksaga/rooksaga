"""Integration check for a disposable CI database."""
import base64
import json
import sys
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


def call(path, body=None, login="guide", expected=200):
    headers = {"Content-Type": "application/json", "X-Rooksaga": "1"}
    if login:
        credentials = login + ":" + login * 6
        headers["Authorization"] = "Basic " + base64.b64encode(credentials.encode()).decode()
    req = Request("http://127.0.0.1:8080" + path, headers=headers,
                  data=json.dumps(body).encode() if body else None)
    try:
        response = urlopen(req, timeout=4)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == expected, (path, response.status, response.read())
        return response.read() if path == "/" else json.load(response)


for _ in range(40):
    try:
        call("/ready")
        break
    except (URLError, ConnectionError):
        time.sleep(1)
assert b"<title>Rooksaga</title>" in call("/")
call("/observations", login=None, expected=401)
if len(sys.argv) == 1:
    for batch, name in enumerate("ABA"):
        data = dict(source="Star club", batch=str(batch), rows=[dict(service_id="7", name=name)])
        assert call("/collections", data)["added"] == 1
        assert call("/collections", data)["added"] == 0
    call("/collections", dict(data, rows=[dict(service_id="7", name="C")]), expected=409)
    call("/collections", dict(data, batch="bad", rows=data["rows"] * 2), expected=422)
    call("/collections", dict(data, source="Garden club"))
    rows = call("/observations")
    assert not rows[0]["reviews"]
    for row, confirmed in zip(rows, [False, True]):
        path = "/observations/%s/reviews" % row["id"]
        decision = dict(answer="Ask the volunteers.", proposal="Volunteers", confirmed=confirmed)
        call(path, decision, "guest", 404)
        call(path, decision)
rows = call("/observations")
assert call("/observations", login="guest") == []
assert len(rows) == 4 and [r["observation"]["name"] for r in rows[1:]] == list("ABA")
assert rows[0]["reviews"][0]["confirmed"] is False
assert rows[1]["reviews"][0]["confirmed"] is True
assert rows[1]["reviews"][0]["reviewer"] == "guide"
assert rows[1]["reviews"][0]["answer"] == "Ask the volunteers."

# Same identifier across clubs is a suggestion, never a silent merge.
assert call("/identity", login="guest") == []
pair, = call("/identity")
assert {pair["first"], pair["second"]} == {rows[0]["id"], rows[1]["id"]}
request = dict(first=pair["second"], second=pair["first"], previous_id=0, outcome="link")
if len(sys.argv) == 1:
    assert pair["history"] == []
    call("/identity", request, "guest", 404)
    call("/identity", dict(request, reviewer="Other"), expected=422)
    call("/identity", dict(request, outcome="undo"), expected=409)
    call("/identity", dict(request, first=rows[2]["id"]), expected=409)
    linked = call("/identity", request)
    call("/identity", request, expected=409)
    call("/identity", dict(request, previous_id=linked["id"], outcome="separate"), expected=409)
else:
    first, = pair["history"]
    assert first["outcome"] == "link" and first["reviewer"] == "guide"
    undone = call("/identity", dict(request, previous_id=first["id"], outcome="undo"))
    call("/identity", dict(request, previous_id=undone["id"], outcome="separate"))
    history = call("/identity")[0]["history"]
    assert [r["outcome"] for r in history] == ["link", "undo", "separate"]
    assert call("/observations") == rows
