from pathlib import Path

from eew_linebot.app import create_app
from eew_linebot.config import Settings
from eew_linebot.subscribers import SubscriberStore


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        channel_secret="test-secret",
        channel_access_token="test-token",
        develop_user_id=None,
        port=9031,
        ws_relay="",
        regions=("tw",),
        data_file=tmp_path / "subs.txt",
    )


def test_home_returns_ok(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings, SubscriberStore(settings.data_file).load())
    response = app.test_client().get("/")
    assert response.status_code == 200


def test_callback_rejects_bad_signature(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings, SubscriberStore(settings.data_file).load())
    response = app.test_client().post(
        "/callback",
        data="{}",
        headers={"X-Line-Signature": "bad"},
    )
    assert response.status_code == 400


# ---- 米其林空位 ----

import base64  # noqa: E402
import hashlib  # noqa: E402
import hmac  # noqa: E402
import json  # noqa: E402

from linebot.v3.messaging import MessagingApi  # noqa: E402


def event(kind: str, **fields) -> dict:
    return {
        "type": kind,
        "mode": "active",
        "timestamp": 1764400000000,
        "source": {"type": "user", "userId": "U123"},
        "webhookEventId": "01TESTEVENT",
        "deliveryContext": {"isRedelivery": False},
        "replyToken": "reply-token",
        **fields,
    }


def post_events(app, settings, *events):
    body = json.dumps({"destination": "Ubot", "events": list(events)})
    digest = hmac.new(settings.channel_secret.encode(), body.encode(), hashlib.sha256).digest()
    return app.test_client().post(
        "/callback",
        data=body,
        headers={"X-Line-Signature": base64.b64encode(digest).decode(), "Content-Type": "application/json"},
    )


def capture_replies(monkeypatch) -> list:
    sent = []
    monkeypatch.setattr(MessagingApi, "reply_message_with_http_info", lambda self, req, *a, **k: sent.append(req.to_dict()))
    return sent


def text_message(text: str) -> dict:
    return event("message", message={"id": "1", "type": "text", "text": text, "quoteToken": "q"})


def test_michelin_text_replies_flex(tmp_path, monkeypatch, service):
    settings = make_settings(tmp_path)
    app = create_app(settings, SubscriberStore(settings.data_file).load(), service)
    sent = capture_replies(monkeypatch)
    assert post_events(app, settings, text_message("米其林 今晚")).status_code == 200
    (reply,) = sent
    assert reply["replyToken"] == "reply-token"
    (message,) = reply["messages"]
    assert message["type"] == "flex" and message["contents"]["type"] == "carousel"
    assert message["quickReply"]["items"][0]["action"]["type"] == "datetimepicker"


def test_michelin_date_picker_postback(tmp_path, monkeypatch, service):
    settings = make_settings(tmp_path)
    app = create_app(settings, SubscriberStore(settings.data_file).load(), service)
    sent = capture_replies(monkeypatch)
    picked = event("postback", postback={"data": "mich|米其林 晚餐 4位", "params": {"date": "2026-11-30"}})
    assert post_events(app, settings, picked).status_code == 200
    message = sent[0]["messages"][0]
    assert message["altText"].startswith("米其林空位｜明天 11/30（一） 晚餐・4 位")


def test_michelin_disabled_ignores_messages(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    app = create_app(settings, SubscriberStore(settings.data_file).load())
    sent = capture_replies(monkeypatch)
    post_events(app, settings, text_message("米其林 今晚"))
    assert sent == []
    post_events(app, settings, text_message("help"))
    assert "米其林" not in sent[0]["messages"][0]["text"]


def test_help_mentions_michelin_when_enabled(tmp_path, monkeypatch, service):
    settings = make_settings(tmp_path)
    app = create_app(settings, SubscriberStore(settings.data_file).load(), service)
    sent = capture_replies(monkeypatch)
    post_events(app, settings, text_message("help"))
    message = sent[0]["messages"][0]
    assert "米其林" in message["text"]
    assert {"type": "message", "label": "米其林空位", "text": "米其林"} in [i["action"] for i in message["quickReply"]["items"]]
