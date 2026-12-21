"""Idempotently seed the demo users into MongoDB ``users``.

Usage:  uv run python scripts/seed_users.py

- bcrypt-hashes SEED_ADMIN_PASSWORD / SEED_USER_PASSWORD from settings
- upserts with ``$setOnInsert`` so existing users keep their passwords
- creates the unique index on ``users.username``
- never prints passwords or hashes
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pymongo.errors import DuplicateKeyError  # noqa: E402

from config.settings import settings  # noqa: E402
from utils.mongo_utils import get_collection  # noqa: E402
from web.common.auth import hash_password  # noqa: E402


def seed_users() -> int:
    users = get_collection("users")
    users.create_index("username", unique=True, name="uniq_username")

    now = datetime.now(timezone.utc)
    specs = [
        (settings.SEED_ADMIN_USERNAME, settings.SEED_ADMIN_PASSWORD, "admin"),
        (settings.SEED_USER_USERNAME, settings.SEED_USER_PASSWORD, "user"),
    ]
    created = 0
    for username, password, role in specs:
        if not username or not password:
            print(f"[skip] {role}: seed username/password 未配置")
            continue
        doc = {
            "username": username,
            "password_hash": hash_password(password),
            "role": role,
            "created_at": now,
        }
        try:
            result = users.update_one(
                {"username": username},
                {"$setOnInsert": doc},
                upsert=True,
            )
            if result.upserted_id is not None:
                created += 1
                print(f"[created] {username} (role={role})")
            else:
                print(f"[exists ] {username} (role={role}) - 未修改已有密码")
        except DuplicateKeyError:
            print(f"[exists ] {username} (role={role}) - 并发创建，未修改已有密码")
    print(
        f"seed_users 完成: 新建 {created} 个，已存在 {len(specs) - created} 个；"
        f"db={settings.MONGO_DB_NAME} collection=users"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(seed_users())
