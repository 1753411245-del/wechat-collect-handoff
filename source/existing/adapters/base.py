"""适配器抽象：把不同微信来源（PC hook / Android frida / mock）统一成事件流。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


class Event:
    __slots__ = ("chat_id", "chat_title", "sender_id", "sender_name",
                 "text", "msg_type", "is_group", "from_self", "raw")

    def __init__(self, chat_id: str, chat_title: str, sender_id: str, sender_name: str,
                 text: str, msg_type: str = "text", is_group: bool = False,
                 from_self: bool = False, raw: Optional[Dict[str, Any]] = None):
        self.chat_id = chat_id
        self.chat_title = chat_title
        self.sender_id = sender_id
        self.sender_name = sender_name
        self.text = text
        self.msg_type = msg_type
        self.is_group = is_group
        self.from_self = from_self
        self.raw = raw or {}

    def __repr__(self) -> str:
        kind = "group" if self.is_group else "private"
        return f"<Event {kind} {self.chat_title}/{self.sender_name}: {self.text[:30]!r}>"


class Adapter:
    """子类实现 start/poll/send/contacts/recent/close。"""

    kind = "base"

    def start(self) -> None:  # pragma: no cover - 由子类覆盖
        raise NotImplementedError

    def poll(self, timeout: float = 1.0) -> List[Event]:
        raise NotImplementedError

    def send(self, to: str, text: str) -> bool:
        raise NotImplementedError

    def typing(self, to: str) -> None:
        """可选：发送"正在输入"。默认无操作。"""

    def contacts(self) -> List[Dict[str, str]]:
        return []

    def recent(self, chat_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        return []

    def close(self) -> None:  # pragma: no cover
        pass
