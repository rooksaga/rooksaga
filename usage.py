"""One record for every model call: who, what, how many tokens and what it cost.

Never prompts, answers, keys or provider payloads. Rows are only added. A later
correction of a call is a new row with the same request_id and a higher revision.
The view counts only the newest one.
"""
import logging
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

from fastapi import Depends, HTTPException

FEATURES = {
    "sample": "App Store sample",
    "article_analysis": "Article suggestions",
    "article_draft": "Markdown draft",
    "service_questions": "Service assistance",
    "component_list": "Components of an application",
    "article_links": "What an article is about",
    "log_explained": "Explanation of log messages",
    "interview": "Asking back in an interview",
    "answer_used": "What follows from an answer",
    "purpose": "What unknown software is",
}
INSERT = """INSERT INTO model_usage
    (tenant,request_id,actor,feature,integration,provider,model,provider_request_id,status,
     input_tokens,output_tokens,currency,charge,charge_state)
    VALUES (%(tenant)s,%(request_id)s,%(actor)s,%(feature)s,%(integration)s,%(provider)s,%(model)s,
     %(provider_request_id)s,%(status)s,%(input_tokens)s,%(output_tokens)s,%(currency)s,%(charge)s,
     %(charge_state)s)
    ON CONFLICT DO NOTHING"""
# The newest row of each call. Filters come after, so a correction can never count twice.
NEWEST = """WITH newest AS (
      SELECT DISTINCT ON (request_id) * FROM model_usage
      WHERE tenant=%(tenant)s AND occurred_at>=%(since)s AND occurred_at<%(until)s
      ORDER BY request_id, revision DESC),
    picked AS (
      SELECT * FROM newest
      WHERE (%(model)s::text='' OR model=%(model)s)
        AND (%(feature)s::text='' OR feature=%(feature)s)
        AND (%(integration)s::text='' OR integration=%(integration)s))
    """
log = logging.getLogger("rooksaga.usage")


def plain(value):
    """Money leaves as text. A float would change the amount."""
    return None if value is None else format(value, "f")


class Meter:
    """Pass one to openrouter.generate. It records each attempt after the outbound call.

    A failed write is logged and shown to the user. It never hides the answer.
    """
    def __init__(self, connect, user, feature, integration=None):
        if feature not in FEATURES:
            raise ValueError("Unknown feature")
        self.connect = connect
        self.row = dict(tenant=user.tenant, actor=user.subject, feature=feature, integration=integration)
        self.note = None

    def __call__(self, event):
        row = dict(self.row, request_id=uuid4(), **event)
        if row["charge"] is None:
            self.note = "Cost of this request: unknown."
        else:
            self.note = ("Cost of this request: %s %s, reported by the provider."
                         % (plain(row["charge"]), row["currency"]))
        try:
            with self.connect() as db:
                db.execute(INSERT, row)
        except Exception as exc:  # The user has paid for the answer. Keep it.
            # Only the type. A database message can repeat stored values.
            log.error("Model usage not recorded: request %s, provider request %s, feature %s, %s",
                      row["request_id"], row["provider_request_id"], row["feature"], type(exc).__name__)
            self.note += " It could not be saved to the usage record. Tell your administrator."

    def explain(self, message):
        return message + " " + self.note if self.note else message


def window(start, end, now):
    """Whole days in UTC. Without dates: the current month up to today."""
    end = end or now.astimezone(timezone.utc).date()
    start = start or end.replace(day=1)
    if start > end or end.year > 9000:
        raise HTTPException(422, "Choose a start date on or before the end date.")

    def midnight(day):
        return datetime.combine(day, time(), timezone.utc)

    return start, end, midnight(start), midnight(end + timedelta(days=1))


def report(db, tenant, since, until, model="", feature="", integration=""):
    values = dict(tenant=tenant, since=since, until=until, model=model, feature=feature,
                  integration=integration)
    totals = db.execute(NEWEST + """SELECT count(*) AS calls,
        sum(input_tokens) AS input_tokens, sum(output_tokens) AS output_tokens,
        count(*) FILTER (WHERE input_tokens IS NULL OR output_tokens IS NULL) AS calls_without_tokens,
        count(*) FILTER (WHERE charge_state='unknown') AS unknown_calls
        FROM picked""", values).fetchone()
    for key in ("input_tokens", "output_tokens"):
        totals[key] = None if totals[key] is None else int(totals[key])
    money = db.execute(NEWEST + """SELECT currency, charge_state, sum(charge) AS amount, count(*) AS calls
        FROM picked WHERE charge_state<>'unknown' GROUP BY currency, charge_state
        ORDER BY currency, charge_state""", values).fetchall()
    recent = db.execute(NEWEST + """SELECT request_id, occurred_at, actor, feature, integration, provider,
        model, status, input_tokens, output_tokens, currency, charge, charge_state, price_version
        FROM picked ORDER BY occurred_at DESC, id DESC LIMIT 100""", values).fetchall()
    choices = {}
    for key in ("model", "feature", "integration"):
        choices[key] = [row["value"] for row in db.execute(
            NEWEST + f"SELECT DISTINCT {key} AS value FROM newest WHERE {key} IS NOT NULL ORDER BY 1",
            values).fetchall()]
    return dict(totals=totals, money=[dict(row, amount=plain(row["amount"])) for row in money],
                recent=[dict(row, charge=plain(row["charge"])) for row in recent], choices=choices)


def register_usage(app, identity, connect):
    from integrations import manager

    @app.get("/usage")
    def view(start: date | None = None, end: date | None = None, model: str = "", feature: str = "",
             integration: str = "", user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403, "Administrator required")
        start, end, since, until = window(start, end, datetime.now(timezone.utc))
        with connect() as db:
            result = report(db, user.tenant, since, until, model, feature, integration)
        return dict(result, start=start, end=end, features=FEATURES)
