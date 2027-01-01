"""Private development API. Credentials identify an installation and reviewer."""
import json
import os
from functools import partial
from fastapi.responses import JSONResponse
from core import settings
# Before anything else reads one of them.
settings.fill()
from core import (
    dots, duties, extensions, groups, impact, inside, inventory, live, locations, people, planned, proposals, redundancy, runs,
    schedule, several, still, tasks, vault, written)
import advice
import amend
import applications
import backups
import catalogue
import ci_page
import components
import containers
import copied
import doubles
import ends
import entitled
import feedback
import incidents
import known_accounts
import leaving
import lessons
import lookup
import mayuse
import nightly
import offerings
import own_report
import owned
import public_names
import quality
import questions
import signins
import subscribed
import together
import used
import versions
from core.auth import install_auth
from core.rights import role
from core.emergency import PAGE as EMERGENCY
from core.local_accounts import LOGIN
from core.first_page import FRESH, SETUP, WHO, register_first_page
from core.first_provider import PROVIDER
from core.sessions import register_sessions
from core.refused import register_refused
from core.policy import POLICY
from core.sign_in_check import register_check
from core.integrations import FORMS, register
from core.inventory import register_inventory
from ci_page import register_ci_page
from core.impact import register_impact
from core.attributes import register_attributes
from core.findings import register_findings
from core.wiring import register_wiring
from core.live import register_live
from starter import register_starter
from core.autopilot import register_autopilot
from core.reading import register_reading
from core.offers import register_offers
from questions import register_questions
from backups import register_backups
from offerings import register_offerings
from lookup import register_lookup
from leaving import register_leaving
from used import register_used
from ends import register_ends
from advice import register_advice
from core.cards import register_cards
from core.rescue import register_rescue
from nightly import register_nightly
from applications import register_applications
from public_names import register_public_names
from catalogue import register_catalogue
from core.handover import register_handover
from core.assign import register_assign
from core.duties import register_duties
from doubles import register_doubles
from ranks import register_ranks
from logs import register_logs
from move import register_move
from told import register_told
from said import register_said
from lessons import register_lessons
from mentions import register_mentions
from incidents import register_incidents
from entitled import register_entitled
from known_accounts import register_accounts
from subscribed import register_subscribed
from core.people import register_people
from core.reconcile import collisions
from core.tasks import register_tasks
from overview import register_overview
from look import register_look
from mypage import register_mypage
from core.words import register_words
from find import register_find
from core.dots import register_dots
from core.parts import register_parts
from own_report import register_own_report
from talk import register_talk
from purpose import register_purpose
from core.planned import register_planned
from core.redundancy import register_redundancy
from core.door import register_door
from personal import register_personal
from connecting import OPEN, register_connecting
from interview import register_interview
from quality import register_quality
from core.proposals import register_proposals
from feedback import register_feedback
from owned import register_owned
from core.libraries import register_libraries
from components import register_components
from installed import register_installed
from agents import register_agents
from mcp_server import PATH as MCP, lifespan, register_mcp
from core.schedule import register_schedule, worker
from core.articles import register_articles
from core.usage import register_usage
from core.textmodel import BudgetExhausted
from core.shared_graph import protected, register_graph

import psycopg
from core.clock import Zone, connect
from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from core.evidence import required

# The generated API pages would answer without a sign-in.
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan(connect, worker(connect)))
identity = protected(install_auth(app, connect))


@app.exception_handler(vault.Locked)
def locked(request, why):
    """Something cannot be saved or opened because of the main key. The text names no key."""
    return JSONResponse({"detail": str(why)}, 409)


register_check(app, identity, connect)
first_page = register_first_page(app, identity, connect)
register_sessions(app, identity, connect)
register_refused(app, identity, connect)
register_graph(app,identity,connect)
# Before the App Store, whose general address would take the connection form of this app.
register_logs(app, identity, connect)
register_accounts(app, identity, connect)
register_entitled(app, identity, connect)
register(app, identity, connect)
register_inventory(app, identity, connect)
register_impact(app, identity, connect)
register_ci_page(app, identity, connect)
register_schedule(app, identity, connect)
register_findings(app, identity, connect)
register_wiring(app, identity, connect)
register_live(app, identity, connect)
register_starter(app, identity, connect)
register_autopilot(app, identity, connect)
register_reading(app, identity, connect)
register_offers(app, identity, connect)
register_questions(app, identity, connect)
register_backups(app, identity, connect)
register_offerings(app, identity, connect)
register_lookup(app, identity, connect)
register_leaving(app, identity, connect)
register_used(app, identity, connect)
register_handover(app, identity, connect)
register_duties(app, identity, connect)
register_assign(app, identity, connect)
register_doubles(app, identity, connect)
register_ranks(app, identity, connect)
register_mentions(app, identity, connect)
register_lessons(app, identity, connect)
register_told(app, identity, connect)
register_said(app, identity, connect)
register_ends(app, identity, connect)
register_public_names(app, identity, connect)
register_applications(app, identity, connect)
register_advice(app, identity, connect)
register_cards(app, identity, connect)
register_rescue(app, identity, connect)
register_nightly(app, identity, connect)
register_catalogue(app, identity, connect)
register_move(app, identity, connect)
register_attributes(app, identity)
register_people(app, identity, connect)
register_tasks(app, identity, connect)
register_overview(app, identity, connect)
register_mypage(app, identity, connect)
register_look(app, identity)
register_words(app, identity)
register_find(app, identity, connect)
register_dots(app, identity, connect)
register_parts(app, identity, connect)
register_own_report(app, identity, connect)
register_talk(app, identity, connect)
register_purpose(app, identity, connect)
register_planned(app, identity, connect)
register_redundancy(app, identity, connect)
register_incidents(app, identity, connect)
extensions.register(app, identity, connect)
# What has no folder of its own yet says here what waits for a person because of it.
for part in (("Incidents","incident",incidents.waiting,"incident:"),("Assets and contracts","owned",owned.waiting,"owned:"),
             ("Feedback","feedback",feedback.waiting,"feedback:"),("Applications","connection",applications.waiting,"applications"),("Backups","copied",offerings.waiting,"copied:"),
             ("Mail domains","mail",subscribed.waiting,"mail:"),("Rooksaga library","lesson",lessons.waiting,"lesson:"),
             ("Updates of devices","lookup",lookup.waiting,"lookup"),("Backup of Rooksaga","backup",nightly.waiting,"backup:"),
             ("Written down twice","identity",doubles.waiting,"same:twice"),("Switched-off accounts","sign-in",known_accounts.waiting,"away:")):
    tasks.bring(*part)
tasks.bring("Questions","question",questions.waiting,"question:",soon=questions.soon)
# The same for suggestions with several records, for what is worth a look at one, and for what follows a decision.
for kind in (together,locations,amend,mayuse,redundancy):
    proposals.bring(kind)
proposals.HINTS.append(advice.about)
proposals.AFTER.append(feedback.follow)
still.MORE.append(backups.still_uses)
# What goes on by itself. Every minute each one is asked, in this order, and decides itself whether there is something to do.
for name,work in (("Reading the sources",schedule.tick),("Ends of support",ends.tick),("Balances",used.tick),*extensions.background(),("Public names",public_names.tick),
                  ("Containers",containers.tick),("Backups of other machines",copied.tick),("Sign-ins",signins.tick),("Mail domains",subscribed.tick),
                  ("Accounts",known_accounts.tick),("Who may use a service",entitled.tick),("Applications",applications.tick),
                  ("Device catalogue",catalogue.tick),("Private files",lambda connect:vault.tick()),("Backup of Rooksaga",nightly.tick)):
    schedule.bring(name,work)
runs.AFTER.append(components.after_run)
# What the core asks others for, each place with those that answer there, in this order. The file with the place says what it wants.
for place,parts in (
        (inventory.ALSO,(questions.for_inventory,leaving.for_inventory,quality.for_inventory,ci_page.for_inventory,applications.for_inventory)),
        (inventory.ARCHIVE,(leaving.proof,)),
        (dots.FEEDS,(own_report.feed,applications.feed,signins.feed,subscribed.feed,inside.feed,versions.feed)),
        (dots.BESIDE,(doubles.beside,versions.beside)),
        (impact.BOXES,(owned.boxes,quality.boxes,applications.boxes)),
        (impact.WAYS,(public_names.ways,)),
        (impact.REMARKS,(offerings.without,)),
        (live.WORK,(offerings.running,)),
        (people.KNOWN_BY,(known_accounts.recognised,)),
        (people.OUTSIDE,(entitled.named,)),
        (groups.DECIDED,(entitled.belongs,)),
        (duties.PARTIES,(owned.parties,)),
        (duties.HELPS,(owned.helps,)),
        (planned.TOUCHED,(entitled.touched,)),
        (written.CALLED,(owned.called,)),
        (several.CONNECTED,(("signins.read",partial(signins.refresh,force=True)),("groups.read",partial(entitled.refresh,force=True)),("copies.read",partial(copied.refresh,force=True)),
                            ("jobs.read",partial(copied.refresh,force=True,what=copied.JOBS)),("runs.read",partial(copied.refresh,force=True,what=copied.RUNS)),
                            ("subscription.read",partial(subscribed.refresh,force=True))))):
    place.extend(parts)
register_door(app)
register_personal(app, identity, connect)
register_connecting(app, identity, connect)
register_interview(app, identity, connect)
register_quality(app, identity, connect)
register_proposals(app, identity, connect)
register_feedback(app, identity, connect)
register_owned(app, identity, connect)
register_subscribed(app, identity, connect)
register_libraries(app, identity, connect)
register_components(app, identity, connect)
register_installed(app, identity, connect)
register_agents(app, identity, connect)
register_mcp(app, connect)
register_articles(app, identity, connect)
register_usage(app, identity, connect)


@app.exception_handler(BudgetExhausted)
def budget_exhausted(request, exc):
    return JSONResponse({"detail": exc.message}, status_code=402)


@app.middleware("http")
async def restrict(request, call_next):
    # Agents send a token in a header instead, which no foreign web page can do.
    if request.method == "POST" and request.url.path not in (MCP,EMERGENCY,EMERGENCY+"/end",SETUP,FRESH,PROVIDER,WHO,LOGIN) and request.url.path not in OPEN and request.headers.get("x-rooksaga") != "1":
        return Response(status_code=403)
    result = await call_next(request)
    result.headers["Referrer-Policy"] = "no-referrer"
    result.headers["Cache-Control"] = "no-store"
    result.headers["X-Frame-Options"] = "DENY"
    result.headers["X-Content-Type-Options"] = "nosniff"
    result.headers["Content-Security-Policy"] = POLICY
    # An open page notices an update by this and loads the new version.
    result.headers["X-Rooksaga-Revision"] = os.getenv("BUILD_REVISION", "local")
    return result


app.add_middleware(Zone)


@app.get("/")
def home(user=Depends(identity)):
    return first_page(user) or (FileResponse("read.html") if role(user) == "guest" else extensions.page("dashboard.html",FORMS))


@app.get("/health")
def health():
    return {"alive": True}


@app.get("/ready")
def ready():
    with connect() as db:
        db.execute("SELECT 1 FROM sighting LIMIT 1")
    return {"ready": True}


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str
    batch: str
    rows: list[dict[str, str]] = Field(min_length=1, max_length=500)


@app.post("/collections")
def ingest(data: Batch, user=Depends(identity)):
    tenant = user.tenant
    ids = set()
    observations = []
    if data.source.strip().casefold().startswith("agent:"):
        raise HTTPException(422, "This name is reserved for what agents observed")
    if not data.source.strip() or not data.batch.strip():
        raise HTTPException(422, "Missing source or batch")
    for number, row in enumerate(data.rows, 1):
        try:
            key = required(row.get("service_id", row.get("serviceId")))
            if (key in ids or row.get("serviceId", key) != key or "source" in row
                    or not (row.keys() & {"name", "host", "hostname", "documentation", "dependency", "depends_on"})):
                raise ValueError()
            for field, value in row.items():
                required(field)
                required(value)
        except ValueError:
            raise HTTPException(422, f"Invalid or duplicate observation in row {number}")
        ids.add(key)
        observations.append((tenant, data.source, data.batch, key, Jsonb(row)))
    args = (tenant, data.source, data.batch)
    payload = json.dumps(data.rows, sort_keys=True)
    with connect() as db:
        inserted = db.execute(
            "INSERT INTO collection(tenant,source,batch,payload) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT DO NOTHING", (*args, payload)).rowcount
        if not inserted:
            previous = db.execute("SELECT payload FROM collection WHERE tenant=%s AND source=%s AND batch=%s",
                                  args).fetchone()
            if previous["payload"] != payload:
                raise HTTPException(409, "Batch already used for different data")
            return {"added": 0}
        with db.cursor() as cur:
            cur.executemany("INSERT INTO sighting(tenant,source,batch,external_id,observation) "
                            "VALUES (%s,%s,%s,%s,%s)", observations)
    return {"added": len(ids)}


@app.get("/observations")
def history(user=Depends(identity)):
    with connect() as db:
        return db.execute("""
          SELECT s.id,s.source,s.batch,s.external_id,s.observation,c.received_at,
          COALESCE((SELECT jsonb_agg(to_jsonb(d) ORDER BY d.id) FROM decision d
                    WHERE d.target=s.id),'[]'::jsonb) AS reviews
          FROM sighting s JOIN collection c USING(tenant,source,batch)
          WHERE s.tenant=%s ORDER BY s.id DESC""", (user.tenant,)).fetchall()


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    answer: str = Field(min_length=1)
    proposal: str = Field(min_length=1)
    confirmed: StrictBool


@app.post("/observations/{target}/reviews")
def review(target: int, data: Review, user=Depends(identity)):
    tenant, reviewer = user.tenant, user.subject
    with connect() as db:
        result = db.execute("""
          INSERT INTO decision(target,reviewer,answer,proposal,question,confirmed)
          SELECT id,%s,%s,%s,'Who normally helps?',%s FROM sighting WHERE tenant=%s AND id=%s
          RETURNING id""", (reviewer, data.answer, data.proposal, data.confirmed, tenant, target)).fetchone()
        if not result:
            raise HTTPException(404, "Unknown observation")
        return result


class IdentityReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first: int = Field(strict=True, gt=0)
    second: int = Field(strict=True, gt=0)
    previous_id: int = Field(strict=True, ge=0)
    outcome: str = Field(pattern="^(link|separate|undo)$")


@app.get("/identity")
def identity_candidates(user=Depends(identity)):
    """Suggest exact local ID collisions. Only the reviewer can establish a link."""
    with connect() as db:
        return collisions(db, user.tenant)


@app.post("/identity")
def decide_identity(data: IdentityReview, user=Depends(identity)):
    tenant, reviewer = user.tenant, user.subject
    with connect() as db:
        records = db.execute("""
            SELECT s.*,
              (SELECT max(id) FROM sighting
               WHERE tenant=s.tenant AND source=s.source AND external_id=s.external_id) AS newest
            FROM sighting s WHERE tenant=%s AND id IN (%s,%s)
            ORDER BY source COLLATE "C"
        """, (tenant, data.first, data.second)).fetchall()
        if len(records) != 2:
            raise HTTPException(404, "Two accessible observations required")
        a, b = records
        if a["source"] == b["source"] or a["external_id"] != b["external_id"]:
            raise HTTPException(422, "Select a matching ID from different sources")
        if any(r["id"] != r["newest"] for r in records):
            raise HTTPException(409, "Evidence changed. Refresh before reviewing.")
        pair = (tenant, a["source"], b["source"], a["external_id"])
        last = db.execute("""
            SELECT id, outcome FROM identity_review
            WHERE tenant=%s AND source_a=%s AND source_b=%s AND external_id=%s
            ORDER BY id DESC LIMIT 1
        """, pair).fetchone()
        if data.previous_id != (last["id"] if last else 0):
            raise HTTPException(409, "Decision changed. Refresh before reviewing.")
        decided = bool(last and last["outcome"] != "undo")
        if decided != (data.outcome == "undo"):
            raise HTTPException(409, "Undo an existing decision before replacing it.")
        # Unique predecessor also guards against two simultaneous reviewers.
        result = db.execute("""
            INSERT INTO identity_review
              (tenant,source_a,source_b,external_id,evidence_a,evidence_b,
               previous_id,outcome,reviewer)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT DO NOTHING RETURNING id
        """, (*pair, a["id"], b["id"], data.previous_id, data.outcome, reviewer)).fetchone()
        if not result:
            raise HTTPException(409, "Another reviewer saved first. Refresh.")
        return result


@app.get("/about")
def about(user=Depends(identity)):
    return {"version": os.getenv("BUILD_VERSION", "local"), "revision": os.getenv("BUILD_REVISION", "local"),
            "branch": os.getenv("BUILD_BRANCH", "local"),
            "auth": os.getenv("AUTH_PLUGIN", "basic")}
