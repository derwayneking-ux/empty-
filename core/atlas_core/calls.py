"""Phone calls through Vapi (vapi.ai): Atlas places a call and a Vapi voice agent talks to the person.

A call reaches someone outside this computer, so it is only placed when the user presses "Place call"
on the card that shows the number and what the agent will say. Keys come from settings
(VAPI_PRIVATE_KEY, VAPI_PHONE_NUMBER_ID), never from code."""

from __future__ import annotations

import re
from typing import Any

import httpx

E164 = re.compile(r"^\+[1-9]\d{6,14}$")
UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
WRONG_ID = ("That's not a Vapi phone number ID. Open Settings, Phone calls, press \"Find my Vapi numbers\" and pick your number "
            "(or copy the ID from dashboard.vapi.ai, Phone Numbers: it looks like 1a2b3c4d-....).")


class CallError(RuntimeError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def normalise(number: str, default_country: str = "") -> str:
    """E.164 form (+18685551234). Numbers without + get the default country code (e.g. "1"), if one is set."""
    raw = (number or "").strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        out = "+" + digits
    elif default_country and len(digits) <= 10:
        out = "+" + re.sub(r"\D", "", default_country) + digits.lstrip("0")
    else:
        out = "+" + digits
    if not E164.match(out):
        raise CallError("That doesn't look like a full phone number. Include the country code, like +1 868 555 1234.")
    return out


class VapiCalls:
    def __init__(self, private_key: str, phone_number_id: str, *, assistant_id: str | None = None,
                 base_url: str = "https://api.vapi.ai", model_provider: str = "openai", model: str = "gpt-4o",
                 voice: dict[str, str] | None = None):
        self.key = private_key
        self.phone_number_id = phone_number_id
        self.assistant_id = assistant_id
        self.base_url = base_url.rstrip("/")
        self.model_provider = model_provider
        self.model = model
        self.voice = voice

    async def _req(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.request(method, self.base_url + path, json=body, headers={"authorization": f"Bearer {self.key}"})
        except httpx.HTTPError as exc:
            raise CallError("Could not reach Vapi. Check your internet connection.", 502) from exc
        if r.status_code in (401, 403):
            raise CallError("Vapi refused the key. Check VAPI_PRIVATE_KEY (the private one, not the public one).", 401)
        if r.status_code >= 400:
            try:
                msg = r.json().get("message")
            except ValueError:
                msg = None
            msg = "; ".join(msg) if isinstance(msg, list) else (msg or r.text[:200])
            if "phoneNumberId" in str(msg) and "UUID" in str(msg):
                raise CallError(WRONG_ID, 400)
            if "International calling is not supported" in str(msg) or "Can't Dial Outbound" in str(msg):
                raise CallError(FREE_NUMBER, 400)
            raise CallError(f"Vapi answered {r.status_code}: {msg}", 502)
        return r.json()

    def _assistant(self, purpose: str, caller: str, user_name: str) -> dict[str, Any]:
        on_behalf = f" on behalf of {user_name}" if user_name else ""
        system = (
            f"You are {caller}, a polite AI assistant making a phone call{on_behalf}. Say early in the call that you "
            f"are an AI assistant. Your task on this call: {purpose}\n"
            "Keep turns short and natural. Do not agree to payments, share personal data beyond the task, or make "
            "commitments the task does not cover. If the person asks you to stop calling or is not the right person, "
            "apologise and end the call. When the task is done, thank them and end the call."
        )
        a: dict[str, Any] = {
            "firstMessage": f"Hi, this is {caller}, an AI assistant calling{on_behalf}. Is now a good time for a quick moment?",
            "model": {"provider": self.model_provider, "model": self.model, "messages": [{"role": "system", "content": system}]},
            "endCallFunctionEnabled": True,
            "maxDurationSeconds": 600,
        }
        if self.voice:
            a["voice"] = self.voice
        return a

    async def place(self, number: str, purpose: str, *, caller: str = "Atlas", user_name: str = "") -> dict[str, Any]:
        body: dict[str, Any] = {"phoneNumberId": self.phone_number_id, "customer": {"number": number}}
        if self.assistant_id:
            body["assistantId"] = self.assistant_id
            body["assistantOverrides"] = {"variableValues": {"purpose": purpose, "user_name": user_name}}
        else:
            body["assistant"] = self._assistant(purpose, caller, user_name)
        data = await self._req("POST", "/call", body)
        return public(data)

    async def numbers(self) -> list[dict[str, Any]]:
        """The phone numbers in this Vapi account, so the person can pick one instead of copying an ID."""
        data = await self._req("GET", "/phone-number")
        items = data if isinstance(data, list) else data.get("results") or data.get("data") or []
        return [{"id": n.get("id"), "number": n.get("number") or n.get("sipUri") or "", "name": n.get("name") or "",
                 "provider": n.get("provider") or "", "free": (n.get("provider") or "") == "vapi"} for n in items if isinstance(n, dict) and n.get("id")]

    async def place_with(self, number: str, assistant: dict[str, Any]) -> dict[str, Any]:
        """Place a call with a one-off assistant (used by the morning briefing to ring the person's own number)."""
        body = {"phoneNumberId": self.phone_number_id, "customer": {"number": number}, "assistant": assistant}
        return public(await self._req("POST", "/call", body))

    async def get(self, call_id: str) -> dict[str, Any]:
        if not re.match(r"^[A-Za-z0-9-]{6,64}$", call_id or ""):
            raise CallError("Unknown call", 404)
        return public(await self._req("GET", f"/call/{call_id}"))


FREE_NUMBER = ("Free Vapi numbers can't ring phones outside the US (and Vapi is phasing out outbound calls on them). "
               "To call Trinidad or anywhere else, buy a number at Twilio (about $1 a month plus call minutes), then in "
               "Vapi open Phone Numbers, Import, Twilio, and pick that number in Atlas.")

# Vapi's endedReason codes, in plain words. Anything not listed is shown as Vapi wrote it.
ENDED: dict[str, str] = {
    "call.start.error-vapi-number-international": FREE_NUMBER,
    "call.start.error-vapi-number-outbound-daily-limit": "Your free Vapi number hit its daily limit of outgoing calls. An imported Twilio number has no such limit.",
    "call.start.error-get-transport": "The phone company refused to place the call, so the phone never rang and nothing was charged.",
    "call.start.error-twilio-credential-rejected": "Twilio rejected the login saved in Vapi for this number. Update the Twilio auth token in Vapi.",
    "call.start.error-get-phone-number": "Vapi couldn't find that phone number. Pick your number again in Settings, Phone calls.",
    "twilio-failed-to-connect-call": "Twilio couldn't connect the call. In Twilio, open Voice, Geo permissions and allow the country you are calling.",
    "sip-outbound-unallocated-number": "That number is not in service. Check the digits and the country code.",
    "sip-outbound-carrier-released-call": "The phone network dropped the call before it connected. Try again in a minute.",
    "customer-did-not-answer": "They didn't pick up.",
    "customer-busy": "The line was busy.",
    "voicemail": "It went to voicemail.",
    "customer-ended-call": "They hung up.",
    "assistant-ended-call": "Atlas finished the call.",
    "silence-timed-out": "The line stayed silent, so the call ended.",
    "exceeded-max-duration": "The call reached the 10 minute limit.",
}


def explain(reason: str | None, message: str | None = None) -> str | None:
    if not reason:
        return None
    if reason in ENDED:
        return ENDED[reason]
    if "Vapi Numbers Can't Dial Outbound" in (message or ""):
        return FREE_NUMBER
    if "21215" in (message or "") or "21216" in (message or ""):
        return "Twilio isn't allowed to call that country yet. In Twilio, open Voice, Geo permissions and tick the country."
    if "21219" in (message or ""):
        return "Your Twilio account is on trial, so it can only call numbers you verified in Twilio. Upgrade it or verify the number."
    return message or reason.replace("-", " ")


def public(d: dict[str, Any]) -> dict[str, Any]:
    art = d.get("artifact") or {}
    ana = d.get("analysis") or {}
    return {
        "id": d.get("id"),
        "status": d.get("status"),
        "ended_reason": d.get("endedReason"),
        "why": explain(d.get("endedReason"), d.get("endedMessage")),
        "number": (d.get("customer") or {}).get("number"),
        "transcript": art.get("transcript") or d.get("transcript"),
        "summary": ana.get("summary") or d.get("summary"),
        "cost": d.get("cost"),
        "started_at": d.get("startedAt"),
        "ended_at": d.get("endedAt"),
    }
