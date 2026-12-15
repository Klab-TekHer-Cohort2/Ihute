"""Africa's Talking USSD and SMS sandbox callbacks."""

import hmac
import logging
import os

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth_routes import normalize_phone
from database import get_db
from ihute_client import ask_ihute
from models import User

router = APIRouter(prefix="/api/channels/africastalking", tags=["Africa's Talking"])
logger = logging.getLogger(__name__)

SMS_API_URL = "https://api.sandbox.africastalking.com/version1/messaging"
USSD_ANSWER_LIMIT = 150
SMS_ANSWER_LIMIT = 300

LANGUAGES = {"1": "rw", "2": "en"}
CROPS = {
    "rw": {"1": "ibigori", "2": "ibishyimbo", "3": "imyumbati", "4": "ibirayi"},
    "en": {"1": "maize", "2": "beans", "3": "cassava", "4": "potatoes"},
}
TOPICS = {
    "rw": {
        "1": "kurwanya udukoko n'indwara",
        "2": "gutera no gutandukanya imbuto",
        "3": "imicungire y'ubutaka n'amazi",
    },
    "en": {
        "1": "pest and disease prevention",
        "2": "planting and spacing",
        "3": "soil and water management",
    },
}


def verify_callback_token(token: str = Query(default="")) -> None:
    expected = (os.getenv("AFRICASTALKING_CALLBACK_TOKEN") or "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="Africa's Talking callback token is not configured.")
    if not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Invalid Africa's Talking callback token.")


def _truncate_message(message: str, limit: int) -> str:
    message = " ".join(message.split())
    if len(message) <= limit:
        return message
    truncated = message[: limit - 3]
    if " " in truncated:
        truncated = truncated.rsplit(" ", 1)[0]
    return truncated.rstrip(" ,;:") + "..."


def _ussd_invalid(language: str) -> str:
    message = "Ihitamo si ryo. Ongera uhamagare." if language == "rw" else "Invalid choice. Please dial again."
    return f"END {message}"


@router.post("/ussd", response_class=PlainTextResponse, dependencies=[Depends(verify_callback_token)])
async def ussd_callback(
    session_id: str = Form(default="", alias="sessionId"),
    service_code: str = Form(default="", alias="serviceCode"),
    phone_number: str = Form(default="", alias="phoneNumber"),
    text: str = Form(default=""),
    db: Session = Depends(get_db),
) -> str:
    del session_id, service_code
    parts = [part.strip() for part in text.split("*")] if text.strip() else []

    if not parts:
        return "CON IHUTE - Hitamo ururimi / Choose language\n1. Kinyarwanda\n2. English"

    language = LANGUAGES.get(parts[0])
    if language is None:
        return _ussd_invalid("rw")
    if len(parts) == 1:
        if language == "rw":
            return "CON Hitamo:\n1. Ibigori\n2. Ibishyimbo\n3. Imyumbati\n4. Ibirayi\n5. Ubutumwa bw'imibare"
        return "CON Choose:\n1. Maize\n2. Beans\n3. Cassava\n4. Potatoes\n5. SMS alerts"

    if parts[1] == "5":
        if len(parts) == 2:
            return (
                "CON Iyemeze ubutumwa:\n1. Kwemera\n2. Guhagarika"
                if language == "rw"
                else "CON SMS alerts:\n1. Subscribe\n2. Unsubscribe"
            )
        if len(parts) == 3 and parts[2] in {"1", "2"}:
            try:
                normalized_phone = normalize_phone(phone_number)
            except HTTPException:
                return _ussd_invalid(language)
            user = db.scalar(select(User).where(User.phone == normalized_phone))
            if user is None:
                return (
                    "END Fungura konti yawe ukoresheje iyi nimero mbere yo kwiyandikisha."
                    if language == "rw"
                    else "END Register an account with this phone number before subscribing."
                )
            user.sms_alerts_enabled = parts[2] == "1"
            db.commit()
            return (
                "END Ubutumwa bw'ibihingwa bwemerewe." if parts[2] == "1" and language == "rw"
                else "END Ubutumwa bw'ibihingwa bwahagaritswe." if parts[2] == "2" and language == "rw"
                else "END SMS alerts are subscribed." if parts[2] == "1"
                else "END SMS alerts are unsubscribed."
            )
        return _ussd_invalid(language)

    crop = CROPS[language].get(parts[1])
    if crop is None:
        return _ussd_invalid(language)
    if len(parts) == 2:
        if language == "rw":
            return "CON Hitamo ingingo:\n1. Udukoko n'indwara\n2. Gutera\n3. Ubutaka n'amazi"
        return "CON Choose a topic:\n1. Pests and diseases\n2. Planting\n3. Soil and water"

    if len(parts) != 3 or parts[2] not in TOPICS[language]:
        return _ussd_invalid(language)

    question = (
        f"Give concise, practical advice for a smallholder farmer in Rwanda about "
        f"{TOPICS[language][parts[2]]} for {crop}. Reply in "
        f"{'Kinyarwanda' if language == 'rw' else 'English'}, in at most two short sentences. "
        "Do not give pesticide dosages."
    )
    try:
        result = await ask_ihute(question=question, reply_language=language)
    except HTTPException as exc:
        logger.warning("USSD advice request failed with HTTP %s.", exc.status_code)
        unavailable = "Serivisi ntiboneka ubu. Ongera ugerageze nyuma." if language == "rw" else (
            "Advice is unavailable now. Please try again later."
        )
        return f"END {unavailable}"

    answer = result.get("answer") if isinstance(result, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        logger.warning("USSD advice service returned no answer.")
        return _ussd_invalid(language)
    return f"END {_truncate_message(answer, USSD_ANSWER_LIMIT)}"


def _sms_credentials() -> tuple[str, str]:
    username = (os.getenv("AFRICASTALKING_USERNAME") or "sandbox").strip()
    api_key = (os.getenv("AFRICASTALKING_API_KEY") or "").strip()
    if not api_key:
        raise HTTPException(status_code=503, detail="Africa's Talking SMS API key is not configured.")
    return username, api_key


async def send_sms(phone_number: str, message: str) -> None:
    if (os.getenv("IHUTE_SMS_ENABLED") or "false").strip().lower() not in {"1", "true", "yes", "on"}:
        logger.info("SMS sending is disabled; not sending to %s.", phone_number)
        return
    username, api_key = _sms_credentials()
    data = {"username": username, "to": phone_number, "message": message}
    sender_id = (os.getenv("AFRICASTALKING_SENDER_ID") or "").strip()
    if sender_id:
        data["from"] = sender_id

    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            SMS_API_URL,
            data=data,
            headers={"apiKey": api_key, "Accept": "application/json"},
        )
        response.raise_for_status()


async def process_incoming_sms(phone_number: str, text: str) -> None:
    cleaned_text = text.strip()
    language = "rw"
    if cleaned_text.lower().startswith("en:"):
        language = "en"
        cleaned_text = cleaned_text[3:].strip()

    if not cleaned_text or cleaned_text.upper() in {"HELP", "MENU", "START"}:
        answer = (
            "Ohereza ikibazo cy'ubuhinzi mu Kinyarwanda. Ku Cyongereza, tangira wandika EN:."
            if language == "rw"
            else "Text your farming question. For Kinyarwanda, send it as usual; for English, start with EN:."
        )
    else:
        try:
            result = await ask_ihute(question=cleaned_text, reply_language=language)
        except HTTPException as exc:
            logger.warning("SMS advice request failed with HTTP %s.", exc.status_code)
            answer = (
                "IHUTE ntiboneka ubu. Ongera ugerageze nyuma."
                if language == "rw"
                else "IHUTE is unavailable now. Please try again later."
            )
        else:
            answer = result.get("answer") if isinstance(result, dict) else None
            if not isinstance(answer, str) or not answer.strip():
                answer = (
                    "Ntabwo nabonye igisubizo. Ongera ugerageze nyuma."
                    if language == "rw"
                    else "I could not find an answer. Please try again later."
                )

    await send_sms(phone_number, _truncate_message(answer, SMS_ANSWER_LIMIT))


@router.post("/sms/inbound", dependencies=[Depends(verify_callback_token)])
async def sms_inbound(
    background_tasks: BackgroundTasks,
    phone_number: str = Form(default="", alias="from"),
    text: str = Form(default=""),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    phone_number = phone_number.strip()
    if not phone_number or len(phone_number) > 30:
        raise HTTPException(status_code=400, detail="A valid sender phone number is required.")
    if len(text) > 1000:
        raise HTTPException(status_code=413, detail="SMS question exceeds the 1000-character limit.")
    cleaned = text.strip().upper()
    if cleaned in {"START", "STOP"}:
        try:
            normalized_phone = normalize_phone(phone_number)
        except HTTPException:
            raise HTTPException(status_code=400, detail="A valid Rwandan sender phone number is required.")
        user = db.scalar(select(User).where(User.phone == normalized_phone))
        if user is not None:
            user.sms_alerts_enabled = cleaned == "START"
            db.commit()
            confirmation = (
                "Ubutumwa bw'ibihingwa bwemerewe." if cleaned == "START"
                else "Ubutumwa bw'ibihingwa bwahagaritswe."
            )
            background_tasks.add_task(send_sms, phone_number, confirmation)
        return {"status": "accepted"}
    background_tasks.add_task(process_incoming_sms, phone_number, text)
    return {"status": "accepted"}
