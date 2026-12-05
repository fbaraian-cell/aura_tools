"""Let an assistant message its own owner, and nobody else, by email or WhatsApp.

The recipient's address and number are read only from the owner's local settings file, never from a message, a web
page or a model's output, so nothing the assistant reads can make it write to someone else. Every message is logged
(time, channel, length; never the text) and there is a daily cap.

Settings file (keep it out of version control):
  {"to_email": "you@example.com", "to_phone": "+15550000000",
   "email": {"from": "assistant@example.com", "app_password": "...", "smtp_host": "smtp.gmail.com", "smtp_port": 465},
   "whatsapp": {"callmebot_apikey": "..."}}

WhatsApp goes through CallMeBot's free gateway, which can only message the number that activated the key. Note that
the message text travels in the request URL to CallMeBot.
"""
from __future__ import annotations

import json
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from pathlib import Path

import httpx

DAILY_CAP = 30
MAX_TEXT = 3500


class NotifyRefused(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Notifier:
    def __init__(self, settings: Path, log: Path | None = None, daily_cap: int = DAILY_CAP):
        self.settings_path = Path(settings)
        self.log_path = Path(log) if log else self.settings_path.with_name("sent.jsonl")
        self.daily_cap = daily_cap
        self._lock = threading.Lock()

    def _settings(self) -> dict:
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def ready(self) -> dict:
        """Which channels are set up. Never returns an address, number or password."""
        s = self._settings()
        email = s.get("email") or {}
        return {"email": bool(s.get("to_email") and email.get("from") and email.get("app_password")),
                "whatsapp": bool(s.get("to_phone") and (s.get("whatsapp") or {}).get("callmebot_apikey"))}

    def _sent_today(self) -> int:
        try:
            start = time.time() - 86400
            return sum(1 for line in self.log_path.read_text(encoding="utf-8").splitlines()
                       if line and json.loads(line).get("at", 0) > start)
        except Exception:
            return 0

    def _log(self, channel: str, chars: int, ok: bool, why: str = "") -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as out:
            out.write(json.dumps({"at": time.time(), "channel": channel, "characters": chars, "ok": ok,
                                  **({"why": why} if why else {})}) + "\n")

    @staticmethod
    def _email(settings: dict, subject: str, text: str, smtp=None) -> None:
        email = settings["email"]
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = email["from"], settings["to_email"], subject
        message.set_content(text)
        host, port = email.get("smtp_host", "smtp.gmail.com"), int(email.get("smtp_port", 465))
        with (smtp or smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30)) as server:
            server.login(email["from"], email["app_password"])
            server.send_message(message)

    @staticmethod
    def _whatsapp(settings: dict, text: str, client=None) -> None:
        with (client or httpx.Client(timeout=httpx.Timeout(30, connect=8))) as http:
            reply = http.get("https://api.callmebot.com/whatsapp.php",
                             params={"phone": settings["to_phone"], "text": text,
                                     "apikey": settings["whatsapp"]["callmebot_apikey"]})
            if reply.status_code != 200 or "error" in reply.text.lower()[:300]:
                raise NotifyRefused("whatsapp_refused")

    def send(self, text: str, channel: str, subject: str = "Update from your assistant", *, smtp=None, client=None) -> dict:
        """One message to the owner. channel: "email" or "whatsapp". Returns {"sent": channel}; raises NotifyRefused."""
        text = (text or "").strip()[:MAX_TEXT]
        if channel not in ("email", "whatsapp") or not text:
            raise NotifyRefused("invalid_message")
        if not self.ready()[channel]:
            raise NotifyRefused(f"{channel}_not_set_up")
        with self._lock:
            if self._sent_today() >= self.daily_cap:
                raise NotifyRefused("daily_cap")
            settings = self._settings()
            try:
                if channel == "email":
                    self._email(settings, subject, text, smtp)
                else:
                    self._whatsapp(settings, text, client)
            except NotifyRefused as error:
                self._log(channel, len(text), False, error.code)
                raise
            except Exception as error:
                self._log(channel, len(text), False, type(error).__name__)
                raise NotifyRefused(f"{channel}_failed") from None
            self._log(channel, len(text), True)
        return {"sent": channel}
