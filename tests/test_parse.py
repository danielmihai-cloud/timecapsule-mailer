import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DB_HOST", "x")

import lambda_function as f  # noqa: E402


def test_unwrap_raw_and_envelope():
    event = {"event": "capsule.sealed", "capsuleId": 1}
    assert f.unwrap(json.dumps(event)) == event
    envelope = {"Type": "Notification", "Message": json.dumps(event)}
    assert f.unwrap(json.dumps(envelope)) == event


def test_format_open_at():
    assert f.format_open_at("2026-12-05T09:05:00Z") == "5 Dec 2026, 09:05 UTC"
