import asyncio

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import africastalking_routes


CALLBACK_TOKEN = "test-callback-token"


def channels_client(monkeypatch):
    monkeypatch.setenv("AFRICASTALKING_CALLBACK_TOKEN", CALLBACK_TOKEN)
    app = FastAPI()
    app.include_router(africastalking_routes.router)
    return TestClient(app)


def test_ussd_returns_con_menus_then_end_advice(monkeypatch):
    client = channels_client(monkeypatch)
    received = {}

    async def fake_ask_ihute(question, reply_language):
        received.update(question=question, reply_language=reply_language)
        return {"answer": "Kuraho ibice byanduye ku gihingwa."}

    monkeypatch.setattr(africastalking_routes, "ask_ihute", fake_ask_ihute)
    url = f"/api/channels/africastalking/ussd?token={CALLBACK_TOKEN}"
    first = client.post(url, data={"sessionId": "s1", "serviceCode": "*801*45#", "phoneNumber": "+250788000000"})
    crop = client.post(
        url,
        data={"sessionId": "s1", "serviceCode": "*801*45#", "phoneNumber": "+250788000000", "text": "1"},
    )
    topic = client.post(
        url,
        data={"sessionId": "s1", "serviceCode": "*801*45#", "phoneNumber": "+250788000000", "text": "1*2"},
    )
    answer = client.post(
        url,
        data={"sessionId": "s1", "serviceCode": "*801*45#", "phoneNumber": "+250788000000", "text": "1*2*1"},
    )

    assert first.text.startswith("CON ")
    assert "Ibigori" in crop.text
    assert topic.text.startswith("CON ")
    assert answer.text == "END Kuraho ibice byanduye ku gihingwa."
    assert received["reply_language"] == "rw"
    assert "ibishyimbo" in received["question"]


def test_ussd_rejects_bad_callback_token(monkeypatch):
    client = channels_client(monkeypatch)

    response = client.post("/api/channels/africastalking/ussd", data={"text": ""})

    assert response.status_code == 403


def test_inbound_sms_sends_rag_answer(monkeypatch):
    client = channels_client(monkeypatch)
    monkeypatch.setenv("AFRICASTALKING_API_KEY", "test-api-key")
    sent = {}

    async def fake_ask_ihute(question, reply_language):
        sent.update(question=question, reply_language=reply_language)
        return {"answer": "Ongera utere imbuto nziza."}

    async def fake_send_sms(phone_number, message):
        sent.update(phone_number=phone_number, message=message)

    monkeypatch.setattr(africastalking_routes, "ask_ihute", fake_ask_ihute)
    monkeypatch.setattr(africastalking_routes, "send_sms", fake_send_sms)
    response = client.post(
        f"/api/channels/africastalking/sms/inbound?token={CALLBACK_TOKEN}",
        data={"from": "+250788000000", "to": "*801*45#", "text": "Ibishyimbo byanjye birwaye"},
    )

    assert response.status_code == 200
    assert response.json() == {"status": "accepted"}
    assert sent["phone_number"] == "+250788000000"
    assert sent["message"] == "Ongera utere imbuto nziza."
    assert sent["reply_language"] == "rw"


def test_sms_en_prefix_requests_english_reply(monkeypatch):
    client = channels_client(monkeypatch)
    monkeypatch.setenv("AFRICASTALKING_API_KEY", "test-api-key")
    sent = {}

    async def fake_ask_ihute(question, reply_language):
        sent.update(question=question, reply_language=reply_language)
        return {"answer": "Plant in well-drained soil."}

    async def fake_send_sms(phone_number, message):
        sent.update(phone_number=phone_number, message=message)

    monkeypatch.setattr(africastalking_routes, "ask_ihute", fake_ask_ihute)
    monkeypatch.setattr(africastalking_routes, "send_sms", fake_send_sms)
    client.post(
        f"/api/channels/africastalking/sms/inbound?token={CALLBACK_TOKEN}",
        data={"from": "+250788000000", "text": "EN: Where should I plant beans?"},
    )

    assert sent["question"] == "Where should I plant beans?"
    assert sent["reply_language"] == "en"


def test_send_sms_uses_africas_talking_sandbox_api(monkeypatch):
    monkeypatch.setenv("AFRICASTALKING_USERNAME", "sandbox")
    monkeypatch.setenv("AFRICASTALKING_API_KEY", "test-api-key")
    monkeypatch.setenv("AFRICASTALKING_SENDER_ID", "")
    monkeypatch.setenv("IHUTE_SMS_ENABLED", "true")
    request_data = {}

    class FakeAsyncClient:
        def __init__(self, timeout):
            request_data["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, **kwargs):
            request_data.update(url=url, **kwargs)
            return httpx.Response(200, request=httpx.Request("POST", url), json={"SMSMessageData": {}})

    monkeypatch.setattr(africastalking_routes.httpx, "AsyncClient", FakeAsyncClient)

    asyncio.run(africastalking_routes.send_sms("+250788000000", "Muraho"))

    assert request_data["url"] == africastalking_routes.SMS_API_URL
    assert request_data["headers"] == {"apiKey": "test-api-key", "Accept": "application/json"}
    assert request_data["data"] == {"username": "sandbox", "to": "+250788000000", "message": "Muraho"}
    assert request_data["timeout"] == 20


def test_ussd_sms_subscription_updates_registered_user(monkeypatch):
    monkeypatch.setenv("AFRICASTALKING_CALLBACK_TOKEN", CALLBACK_TOKEN)
    user = type("User", (), {"sms_alerts_enabled": False})()

    class FakeDb:
        def scalar(self, _query):
            return user

        def commit(self):
            return None

    app = FastAPI()
    app.include_router(africastalking_routes.router)
    app.dependency_overrides[africastalking_routes.get_db] = lambda: FakeDb()
    client = TestClient(app)

    response = client.post(
        f"/api/channels/africastalking/ussd?token={CALLBACK_TOKEN}",
        data={"phoneNumber": "0788000000", "text": "1*5*1"},
    )

    assert response.text == "END Ubutumwa bw'ibihingwa bwemerewe."
    assert user.sms_alerts_enabled is True


def test_sms_sending_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv("IHUTE_SMS_ENABLED", raising=False)

    async def unexpected_post(*_args, **_kwargs):
        raise AssertionError("SMS API should not be called")

    asyncio.run(africastalking_routes.send_sms("+250788000000", "Muraho"))
