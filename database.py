import json
import os

DB_FILE = "bot_data.json"

DEFAULT_DATA = {
    "owner_guid": "U0HZiTa0fea1fad0451d56141e797be9",
    "pending_owner": None,
    "admins": [],
    "vips": [],
    "target_group": None,
    "active": True,
    "owner_gif": {"file_id": None, "caption": ""},
    "owner_voice": {"file_id": None, "enabled": False},
    "playlists": {},
    "game_scores": {}
}

class Database:
    def __init__(self, path=DB_FILE):
        self.path = path
        self.data = self._load()

    def _load(self):
        if os.path.exists(self.path):
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
                for k, v in DEFAULT_DATA.items():
                    data.setdefault(k, v)
                return data
        return DEFAULT_DATA.copy()

    def save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)

    def is_owner(self, guid):
        return guid == self.data["owner_guid"]

    def is_admin(self, guid):
        return self.is_owner(guid) or guid in self.data["admins"]

    def is_vip(self, guid):
        return self.is_admin(guid) or guid in self.data["vips"]
