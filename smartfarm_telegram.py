"""텔레그램 개인 채팅으로 농장 알림과 승인 버튼을 전달한다."""

import json
import os
import re
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from queue import Empty, SimpleQueue
from typing import Callable
from urllib.error import HTTPError
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class Decision:
    request_id: str
    approve: bool
    reply: Callable[[str], None]


@dataclass(frozen=True)
class Notice:
    method: str
    payload: dict
    expires_at: float


class Telegram:
    @classmethod
    def from_environment(cls, status):
        token = os.environ.get("SMARTFARM_TELEGRAM_TOKEN", "").strip()
        chat_id = os.environ.get("SMARTFARM_TELEGRAM_CHAT_ID", "").strip()
        if not token and not chat_id:
            return None
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) or not re.fullmatch(r"[1-9][0-9]*", chat_id):
            raise ValueError("텔레그램 봇 토큰과 관리자 개인 채팅 ID를 함께 설정해 주세요.")
        return cls(token, int(chat_id), status)

    def __init__(self, token: str, chat_id: int, status):
        self.url = f"https://api.telegram.org/bot{token}/"
        self.chat_id = chat_id
        self.status = status
        self.outgoing = SimpleQueue()
        self.incoming = SimpleQueue()
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.worker, name="smartfarm-telegram", daemon=True)
        self.offset = 0

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopped.set()

    def get_decisions(self):
        decisions = []
        while True:
            try:
                decisions.append(self.incoming.get_nowait())
            except Empty:
                return decisions

    def notify(self, text, approval=None):
        payload = {"chat_id": self.chat_id, "text": text}
        expires_at = time.time() + 3600
        if approval:
            keyboard = [
                {"text": "승인", "callback_data": f"yes:{approval.id}"},
                {"text": "거절", "callback_data": f"no:{approval.id}"},
            ]
            payload["reply_markup"] = {"inline_keyboard": [keyboard]}
            expires_at = approval.expires_at
        self.outgoing.put(Notice("sendMessage", payload, expires_at))

    def respond(self, callback_id: str, text: str):
        payload = {"callback_query_id": callback_id, "text": text}
        self.outgoing.put(Notice("answerCallbackQuery", payload, time.time() + 10))

    def is_owner(self, message, user):
        chat = message.get("chat", {})
        return chat.get("type") == "private" and chat.get("id") == user.get("id") == self.chat_id

    def handle_update(self, update):
        if callback := update.get("callback_query"):
            if not self.is_owner(callback.get("message", {}), callback.get("from", {})):
                return
            data = re.fullmatch(r"(yes|no):([0-9a-f]{16})", callback.get("data", ""))
            if data is None:
                return
            choice, request_id = data.groups()
            callback_id = callback["id"]
            self.incoming.put(Decision(request_id, choice == "yes", lambda text: self.respond(callback_id, text)))
        elif message := update.get("message"):
            if self.is_owner(message, message.get("from", {})) and message.get("text") in ("/start", "/status"):
                self.notify(self.status())

    def api(self, method, payload):
        request = Request(
            self.url + method, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=8) as response:
            data = json.load(response)
        if not data.get("ok"):
            raise OSError("텔레그램 요청 실패")
        return data["result"]

    def worker(self):
        pending = deque()
        disconnected = False
        send_retry_at = 0
        while not self.stopped.is_set():
            try:
                while True:
                    pending.append(self.outgoing.get_nowait())
            except Empty:
                pass
            now = time.time()
            pending = deque(notice for notice in pending if notice.expires_at > now)
            try:
                if pending and now >= send_retry_at:
                    for _ in range(min(len(pending), 8)):
                        notice = pending.popleft()
                        if notice.expires_at <= time.time():
                            continue
                        try:
                            self.api(notice.method, notice.payload)
                        except HTTPError as exc:
                            code = exc.code
                            exc.close()
                            # 지난 버튼 응답은 실패해도 다른 알림을 계속 보낸다.
                            if notice.method == "answerCallbackQuery" and code == 400:
                                continue
                            pending.appendleft(notice)
                            send_retry_at = time.time() + 10
                            print(f"[텔레그램] 발송 실패 (HTTP {code}) · 다시 시도합니다.", file=sys.stderr)
                            break
                        except (OSError, ValueError):
                            pending.appendleft(notice)
                            send_retry_at = time.time() + 10
                            raise
                updates = self.api("getUpdates", {
                    "offset": self.offset, "timeout": 3, "allowed_updates": ["message", "callback_query"],
                })
                for update in updates:
                    self.handle_update(update)
                    self.offset = update["update_id"] + 1
                if disconnected:
                    print("[텔레그램] 연결 복구", flush=True)
                    disconnected = False
            except (OSError, ValueError) as exc:
                code = f" (HTTP {exc.code})" if isinstance(exc, HTTPError) else ""
                if isinstance(exc, HTTPError):
                    exc.close()
                if not disconnected:
                    print(f"[텔레그램] 연결 오류{code} · 다시 시도합니다.", file=sys.stderr)
                    disconnected = True
                self.stopped.wait(5)
