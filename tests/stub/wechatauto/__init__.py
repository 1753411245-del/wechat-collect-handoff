# -*- coding: utf-8 -*-
"""仅用于测试采集脚本逻辑的最小桩：不接触真实微信，数据为构造样本。"""
import time

__version__ = "stub-1.0"

SELF = {"username": "wxid_selfacct", "nick_name": "运营助手"}

GROUPS = [
    {"username": "111@chatroom", "name": "A组-示例群", "owner": "wxid_selfacct",
     "member_count": 42, "members": []},
    {"username": "222@chatroom", "name": "B组-示例群", "owner": "wxid_owner2",
     "member_count": 18, "members": []},
]

# group -> 消息列表（sort_seq 递增）
MSGS = {
    "111@chatroom": [
        {"local_id": 11, "shard": "message_0.db", "sort_seq": 1001, "type": "文本",
         "sender_id": 7, "sender_username": "wxid_farmer1", "create_time": 1763700000,
         "content": "wxid_farmer1:\n菌剂什么时候用比较好"},
        {"local_id": 12, "shard": "message_0.db", "sort_seq": 1002, "type": "图片",
         "sender_id": 7, "sender_username": "wxid_farmer1", "create_time": 1763700060,
         "content": "wxid_farmer1:\n[图片]"},
    ],
    "222@chatroom": [
        {"local_id": 21, "shard": "message_0.db", "sort_seq": 2001, "type": "文本",
         "sender_id": 9, "sender_username": "wxid_operator", "create_time": 1763700100,
         "content": "wxid_operator:\n本周活动方案已发群公告"},
    ],
}


class WeChatDB:
    def __init__(self, db_dir=None, keys_file=None, workdir=None, account=None, master_key=None):
        self.db_dir = db_dir
        self.account = account or SELF["username"]

    def get_self_info(self):
        return dict(SELF)

    def get_groups(self):
        return [dict(g) for g in GROUPS]

    def get_nickname(self, user):
        for g in GROUPS:
            if g["username"] == user:
                return g["name"]
        return user

    def get_sessions(self, limit=100):
        return [{"username": g["username"], "unread": 0} for g in GROUPS] + \
               [{"username": "filehelper", "unread": 0}]

    def get_messages(self, user, limit=20, offset=0):
        rows = list(MSGS.get(user, []))
        rows.sort(key=lambda m: m["sort_seq"])
        return rows[-limit:] if limit else rows

    def get_new_messages(self, user, since_seq=0, limit=200):
        rows = [m for m in MSGS.get(user, []) if m["sort_seq"] > int(since_seq or 0)]
        rows.sort(key=lambda m: m["sort_seq"])
        return rows[:limit]


def list_accounts(db_dir=None):
    return [{"account": SELF["username"], "wxid": SELF["username"], "path": "/tmp/stub",
             "last_activity": int(time.time()), "self_nick": SELF["nick_name"]}]
