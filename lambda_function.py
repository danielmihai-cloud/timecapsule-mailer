"""timecapsule-dev-mailer: AWS Lambda function, triggered by the SQS queue timecapsule-dev-mail.

What it does (the work the web server used to do inside the "Seal capsule" request):
  * capsule.sealed  -> waits MAIL_DELAY_SECONDS (imitates a slow mail server) and writes the
                       "email" as a row into the notifications table;
  * invocation record of timecapsule-dev-opener (Lambda destination, has "responsePayload")
                    -> writes one "capsule is open" notification per opened capsule.

SQS delivers every message at least once, so a message can arrive twice. Writing is idempotent:
inside one transaction the function takes an advisory lock for the capsule and inserts the row
only if the same notification does not exist yet.

Settings come from environment variables (no keys in code):
  DB_HOST, DB_PORT, DB_DATABASE, DB_USERNAME, DB_PASSWORD, MAIL_DELAY_SECONDS
"""
import json
import logging
import os
import ssl
import time
from datetime import datetime

import pg8000.native

logger = logging.getLogger()
logger.setLevel(logging.INFO)

MAIL_DELAY_SECONDS = int(os.environ.get("MAIL_DELAY_SECONDS", "3"))

_connection = None  # reused by warm invocations of the same execution environment


def _connect():
    # RDS accepts only encrypted connections. The certificate is not verified here, the same
    # as PGSSLMODE=no-verify for Node.js (traffic stays inside the VPC).
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return pg8000.native.Connection(
        user=os.environ["DB_USERNAME"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", "5432")),
        database=os.environ["DB_DATABASE"],
        ssl_context=context,
        timeout=5,
    )


def _db():
    global _connection
    if _connection is None:
        _connection = _connect()
    return _connection


def _reset():
    global _connection
    try:
        if _connection is not None:
            _connection.close()
    except Exception:  # the connection is already broken
        pass
    _connection = None


def unwrap(body):
    """Returns the event as a dict. With 'Raw message delivery' off, SNS wraps it in an envelope."""
    data = json.loads(body)
    if data.get("Type") == "Notification" and "Message" in data:
        data = json.loads(data["Message"])
    return data


def format_open_at(iso):
    """'2026-12-05T10:00:00Z' -> '5 Dec 2026, 10:00 UTC' (the format the web app used)."""
    moment = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")
    return f"{moment.day} {moment:%b %Y, %H:%M} UTC"


def notify(capsule_id, recipient, message):
    """Writes a notification once. Returns True if a row was created, False if it already existed."""
    db = _db()
    db.run("START TRANSACTION")
    try:
        # Two copies of one message may run at the same time: the second waits here
        # until the first one has committed, and then sees its row.
        db.run("SELECT pg_advisory_xact_lock(:id)", id=capsule_id)
        db.run(
            """INSERT INTO notifications (capsule_id, user_id, recipient, message)
               SELECT c.id, c.user_id, :recipient, :message
                 FROM capsules c
                WHERE c.id = :id
                  AND NOT EXISTS (SELECT 1 FROM notifications n
                                   WHERE n.capsule_id = c.id AND n.message = :message)""",
            id=capsule_id,
            recipient=recipient,
            message=message,
        )
        created = db.row_count == 1
        db.run("COMMIT")
    except Exception:
        db.run("ROLLBACK")
        raise
    return created


def process(body):
    event = unwrap(body)

    if event.get("event") == "capsule.sealed":
        time.sleep(MAIL_DELAY_SECONDS)
        message = f'Capsule "{event["title"]}" was sealed for you until {format_open_at(event["openAt"])}.'
        created = notify(event["capsuleId"], event["recipient"], message)
        logger.info("sealed capsule=%s notification_created=%s", event["capsuleId"], created)

    elif "responsePayload" in event:  # invocation record from timecapsule-dev-opener
        for capsule in (event["responsePayload"] or {}).get("capsules", []):
            message = f'Your capsule "{capsule["title"]}" is now open.'
            created = notify(capsule["capsuleId"], capsule["recipient"], message)
            logger.info("opened capsule=%s notification_created=%s", capsule["capsuleId"], created)

    else:
        # A message in an unknown format would fail on every retry, so skip it and log it.
        logger.warning("unknown message skipped, keys=%s", sorted(event.keys()))


def lambda_handler(event, context):
    # Partial batch response: only messages that failed return to the queue,
    # the rest of the batch is deleted.
    failures = []
    for record in event["Records"]:
        try:
            process(record["body"])
        except Exception:
            logger.exception("message %s failed", record["messageId"])
            _reset()
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
