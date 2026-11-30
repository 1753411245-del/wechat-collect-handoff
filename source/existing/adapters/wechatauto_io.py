"""微信 4.x 适配器：基于 wechatauto-replica（不注入、不降版本，直连本机 4.x 客户端）。

    pip install wechatauto-replica        # 导入名是 wechatauto

它做两件事，正好对应收和发：
  收——解密 xwechat_files/.../db_storage 下的 contact.db / message_*.db，读本地消息（版本不敏感）
  发——UIA / 坐标 + 剪贴板 驱动微信窗口发送（需要微信 4.1.12+，作者的适配区间）

因此本适配器：
  收消息优先用 Listener（回调，秒级）；不可用时退回轮询 get_messages + local_id 水位线
  发消息用 WeChatGUI.send_msg（首次发送时才初始化，接收不需要窗口）

配置（config.json → adapter.wechatauto）：
  watch_chats    要接管的会话（昵称/备注/群名/wxid 都行）；留空则自动监听最近 30 个会话
  groups         哪些是群（用于 is_group；留空也能按 @chatroom 自动判断）
  poll_interval  轮询/监听间隔秒数
  account        多账号时显式指定 wxid
  disable_ocr    true = 强制关 OCR（Python 3.13 没有 winsdk 时会自动关）
"""
from __future__ import annotations

import time
from queue import Empty, Queue
from typing import Any, Dict, List, Optional

from .base import Adapter, Event

# 微信消息类型：1 文本，3 图片，34 语音，43 视频，49 应用/链接，10000 系统
def _seq(msg: Any) -> int:
    """水位线用 sort_seq：local_id 只在单个分片内唯一，跨分片会重复。"""
    if not isinstance(msg, dict):
        return 0
    try:
        return int(msg.get("sort_seq") or msg.get("local_id") or msg.get("msg_id") or 0)
    except (TypeError, ValueError):
        return 0


MSG_TYPE_MAP = {1: "text", 3: "image", 34: "voice", 43: "video", 47: "sticker",
                48: "location", 49: "app", 50: "call", 10000: "system",
                10002: "system", 11000: "sticker"}

# 包里的 type 是中文名（见 wechatauto/db.py 的 MSG_TYPE_NAMES），不是数字
TYPE_NAMES = {"文本": "text", "图片": "image", "语音": "voice", "视频": "video",
              "动画表情": "sticker", "表情": "sticker", "位置": "location",
              "文件/链接/卡片": "app", "链接": "app", "系统消息": "system",
              "音视频通话": "call", "红包": "app"}


class WechatautoAdapter(Adapter):
    kind = "wechatauto"

    def __init__(self, cfg: Dict[str, Any]):
        self.cfg = cfg
        self.opt = (cfg.get("adapter") or {}).get("wechatauto") or {}
        self.watch: List[str] = list(self.opt.get("watch_chats") or [])
        self.groups = set(self.opt.get("groups") or [])
        self.interval = float(self.opt.get("poll_interval", 1.0))
        self.batch = int(self.opt.get("batch_size", 20))
        self.account = self.opt.get("account") or None

        self.db: Any = None
        self.gui: Any = None
        self.listener: Any = None
        self.self_wxid = ""
        self.self_name = ""
        self._q: "Queue[Event]" = Queue()
        self._seen: Dict[str, int] = {}          # chat -> 已处理的 sort_seq 水位
        self._last_poll = 0.0
        self.listening = False

    # ---------------- 启动 ----------------
    def start(self) -> None:
        try:
            from wechatauto import WeChatDB
        except ImportError:
            raise RuntimeError(
                "没装 wechatauto-replica。执行：\n"
                "    pip install wechatauto-replica\n"
                "（导入名是 wechatauto；只支持 Windows + 微信 4.1.12+）"
            )
        self._tune_ocr()

        kwargs = {"account": self.account} if self.account else {}
        self.db = WeChatDB(**kwargs)

        info = {}
        for fn in ("get_self_info", "self_info"):
            f = getattr(self.db, fn, None)
            if callable(f):
                try:
                    info = f() or {}
                    break
                except Exception:  # noqa: BLE001
                    continue
        if isinstance(info, dict):
            self.self_name = str(info.get("nickname") or info.get("name") or "")
            self.self_wxid = str(info.get("wxid") or info.get("username") or "")
        print("[wechatauto] 账号：%s (%s)" % (self.self_name or "?", self.self_wxid or "?"))

        if self.watch:
            resolved = [self._resolve(w) for w in self.watch]
            if resolved != self.watch:
                print("[wechatauto] 名称已解析：%s" % list(zip(self.watch, resolved)))
            self.watch = resolved
        if not self.watch:
            self.watch = self._top_chats()
            print("[wechatauto] 未配置 watch_chats，自动取最近 %d 个会话" % len(self.watch))
        print("[wechatauto] 监听目标：%s" % (self.watch or "(空)"))

        self.listening = self._start_listener()

    def _tune_ocr(self) -> None:
        """winsdk 只有 cp38~cp312 的轮子；Python 3.13 上装不了，就把它关掉。

        作者在 param.py 里写明：ENABLE_OCR=False 时"发送主路径（UIA）不受影响"，
        只是侧栏查找/搜索下拉/发送按钮兜底这类辅助定位会明确失败而不是盲点。
        所以 3.13 也能跑，只是容错面小一点。
        """
        forced = self.opt.get("disable_ocr")
        have_winsdk = True
        try:
            import winsdk  # noqa: F401
        except Exception:  # noqa: BLE001
            have_winsdk = False
        if have_winsdk and not forced:
            return
        try:
            from wechatauto import WxParam
            WxParam.ENABLE_OCR = False
            reason = "按配置关闭" if forced else "未安装 winsdk（Python 3.13 装不了）"
            print("[wechatauto] OCR 已关闭（%s），发送改走 UIA 路径" % reason)
        except Exception as e:  # noqa: BLE001
            print("[wechatauto] 无法设置 ENABLE_OCR：%r（继续）" % (e,))

    def _top_chats(self, limit: int = 30) -> List[str]:
        out: List[str] = []
        try:
            for s in self._sessions(limit):
                u = str(s.get("username") or s.get("wxid") or "")
                if u:
                    out.append(u)
        except Exception as e:  # noqa: BLE001
            print("[wechatauto] 取会话失败：%r" % (e,))
        return out

    def _sessions(self, limit: int = 50) -> List[Dict[str, Any]]:
        f = getattr(self.db, "get_sessions", None)
        if not callable(f):
            return []
        try:
            return list(f(limit=limit) or [])
        except TypeError:
            try:
                return list(f(limit) or [])
            except Exception:  # noqa: BLE001
                return []
        except Exception:  # noqa: BLE001
            return []

    # ---------------- 收消息：Listener 优先 ----------------
    def _start_listener(self) -> bool:
        try:
            from wechatauto.db import Listener  # 官方回调式监听
        except Exception as e:  # noqa: BLE001
            print("[wechatauto] 没有 Listener（%r），改用轮询模式" % (e,))
            return False
        try:
            self.listener = Listener(self.db, interval=self.interval)
        except Exception as e:  # noqa: BLE001
            print("[wechatauto] Listener 初始化失败（%r），改用轮询" % (e,))
            return False

        for chat in self.watch:
            try:
                self.listener.add_listener(chat, self._make_cb(chat))
            except Exception as e:  # noqa: BLE001
                print("[wechatauto] 监听 %s 失败：%r" % (chat, e))
        try:
            self.listener.start()
            print("[wechatauto] Listener 已启动（回调模式，间隔 %.1fs）" % self.interval)
            return True
        except Exception as e:  # noqa: BLE001
            print("[wechatauto] Listener.start 失败（%r），改用轮询" % (e,))
            return False

    def _make_cb(self, chat: str):
        def cb(msg: Any, _listener: Any = None) -> None:
            try:
                ev = self._to_event(chat, msg)
                if ev:
                    self._q.put(ev)
            except Exception as e:  # noqa: BLE001
                print("[wechatauto] 回调解析失败：%r" % (e,))
        return cb

    # ---------------- 收消息：轮询兜底 ----------------
    def poll(self, timeout: float = 1.0) -> List[Event]:
        if not self.db:
            time.sleep(0.2)
            return []
        if self.listening:
            try:
                return [self._q.get(timeout=timeout)]
            except Empty:
                return []

        now = time.time()
        if now - self._last_poll < self.interval:
            time.sleep(min(0.2, self.interval))
            return []
        self._last_poll = now

        out: List[Event] = []
        for chat in self.watch:
            out.extend(self._poll_chat(chat))
        return out

    def _poll_chat(self, chat: str) -> List[Event]:
        msgs = self._messages(chat, self.batch)
        if not msgs:
            return []
        watermark = self._seen.get(chat)
        events: List[Event] = []
        top = watermark or 0
        for m in msgs:
            lid = _seq(m)
            top = max(top, lid)
            if watermark is not None and lid <= watermark:
                continue
            ev = self._to_event(chat, m)
            if ev:
                events.append(ev)
        self._seen[chat] = top
        if watermark is None:
            # 第一次读只记水位，不回复历史
            print("[wechatauto] %s 基线 %d 条（历史不回复）" % (chat, len(msgs)))
            return []
        return events

    def _messages(self, chat: str, limit: int) -> List[Dict[str, Any]]:
        f = getattr(self.db, "get_messages", None)
        if not callable(f):
            return []
        for args, kwargs in (((chat,), {"limit": limit}), ((chat, limit), {})):
            try:
                return list(f(*args, **kwargs) or [])
            except TypeError:
                continue
            except Exception as e:  # noqa: BLE001
                print("[wechatauto] 读 %s 失败：%r" % (chat, e))
                return []
        return []

    # ---------------- 消息 -> 事件 ----------------
    def _to_event(self, chat: str, m: Any) -> Optional[Event]:
        if isinstance(m, str):
            content, sender, mtype = m, "", 1
        else:
            content = str(m.get("content") or "")
            sender = str(m.get("sender_id") or m.get("sender") or "")
            mtype = m.get("type")
        if not content.strip():
            return None
        is_group = chat.endswith("@chatroom") or chat in self.groups
        return Event(
            chat_id=chat,
            chat_title=self._nickname(chat),
            sender_id=sender or chat,
            sender_name=sender or chat,
            text=content,
            msg_type=self._type_name(mtype),
            is_group=is_group,
            from_self=bool(self.self_wxid and sender == self.self_wxid),
            raw={"type": mtype, "local_id": (m or {}).get("local_id") if isinstance(m, dict) else None},
        )

    def _resolve(self, who: str) -> str:
        """昵称/备注/群名 -> username（get_messages 只认 username）。"""
        if not who:
            return who
        try:
            for s in self._sessions(300):
                u = str(s.get("username") or s.get("wxid") or "")
                if who in (u, self._nickname(u)):
                    return u
        except Exception:  # noqa: BLE001
            pass
        f = getattr(self.db, "search_contact", None)
        if callable(f):
            try:
                for hit in f(who) or []:
                    u = hit.get("username") or hit.get("wxid")
                    if u:
                        return str(u)
            except Exception:  # noqa: BLE001
                pass
        return who

    @staticmethod
    def _type_name(t: Any) -> str:
        if isinstance(t, str):
            return TYPE_NAMES.get(t, "text" if t.isdigit() and t == "1" else "other")
        try:
            return MSG_TYPE_MAP.get(int(t), "other")
        except (TypeError, ValueError):
            return "other"

    def _nickname(self, username: str) -> str:
        f = getattr(self.db, "get_nickname", None)
        if callable(f):
            try:
                return str(f(username) or username)
            except Exception:  # noqa: BLE001
                pass
        return username

    # ---------------- 发消息 ----------------
    def _ensure_gui(self) -> Any:
        if self.gui is not None:
            return self.gui
        try:
            from wechatauto import WeChatGUI
        except Exception as e:  # noqa: BLE001
            print("[wechatauto] 拿不到 WeChatGUI：%r" % (e,))
            return None
        try:
            self.gui = WeChatGUI()
            print("[wechatauto] 发送引擎已就绪（会驱动微信窗口，锁屏不可用）")
        except Exception as e:  # noqa: BLE001
            print("[wechatauto] WeChatGUI 初始化失败：%r" % (e,))
            self.gui = None
        return self.gui

    def send(self, to: str, text: str) -> bool:
        gui = self._ensure_gui()
        if gui is None:
            return False
        calls = (
            lambda: gui.send_msg(text, who=to),
            lambda: gui.send_msg(text, to),
            lambda: gui.send_msg(to, text),
        )
        for i, call in enumerate(calls):
            try:
                ret = call()
                return ret is not False
            except TypeError as e:
                if i == len(calls) - 1:
                    print("[wechatauto] send_msg 签名不匹配：%r" % (e,))
            except Exception as e:  # noqa: BLE001
                print("[wechatauto] 发送失败：%r" % (e,))
                return False
        return False

    # ---------------- 只读 ----------------
    def contacts(self) -> List[Dict[str, str]]:
        out: List[Dict[str, str]] = []
        for s in self._sessions(80):
            u = str(s.get("username") or s.get("wxid") or "")
            if not u:
                continue
            out.append({
                "wxid": u,
                "name": self._nickname(u),
                "type": "group" if u.endswith("@chatroom") else "private",
                "unread": str(s.get("unread") or 0),
            })
        return out

    def recent(self, chat_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        rows = self._messages(chat_id, limit)
        out = []
        for m in rows:
            out.append({"time": m.get("create_time"),
                        "sender": m.get("sender_id"),
                        "type": MSG_TYPE_MAP.get(int(m.get("type") or 1), "other"),
                        "content": m.get("content")})
        return out

    def close(self) -> None:
        if self.listener is not None:
            try:
                self.listener.stop()
            except Exception:  # noqa: BLE001
                pass
        self.listener = None
        self.gui = None
