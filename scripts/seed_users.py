"""Idempotently seed demo users, holdings and Phase 2 collection indexes.

Usage:  uv run python scripts/seed_users.py

- creates/updates the three demo users without resetting existing passwords
- assigns the internal ``account_id`` (never printed or returned by HTTP APIs)
- resets holdings for the three demo users to their contract v2.0 examples
- creates holdings / handoff_tickets indexes idempotently
- never prints passwords, password hashes or internal account IDs
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pymongo import ASCENDING, DESCENDING  # noqa: E402
from pymongo.errors import DuplicateKeyError  # noqa: E402

from config.fund_catalog import FUND_BY_CODE  # noqa: E402
from config.settings import settings  # noqa: E402
from utils.mongo_utils import get_collection  # noqa: E402
from web.common.auth import hash_password  # noqa: E402

HOLDING_CODES = ("005827", "110006", "513050")


def _demo_user_specs() -> list[tuple[str, str, str, str]]:
    return [
        (
            settings.SEED_ADMIN_USERNAME,
            settings.SEED_ADMIN_PASSWORD,
            "admin",
            "ACCT-2026-0001",
        ),
        (
            settings.SEED_USER_USERNAME,
            settings.SEED_USER_PASSWORD,
            "user",
            "ACCT-2026-0002",
        ),
        (
            settings.SEED_USER_NO_HOLD_USERNAME,
            settings.SEED_USER_NO_HOLD_PASSWORD,
            "user",
            "ACCT-2026-0003",
        ),
    ]


def _ensure_indexes() -> None:
    get_collection("users").create_index(
        "account_id", unique=True, sparse=True, name="uniq_account_id"
    )
    get_collection("holdings").create_index(
        [("username", ASCENDING), ("fund_code", ASCENDING)],
        unique=True,
        name="uniq_holding_user_fund",
    )
    tickets = get_collection("handoff_tickets")
    tickets.create_index("ticket_no", unique=True, name="uniq_handoff_ticket_no")
    tickets.create_index(
        [("conversation_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_handoff_conversation_created",
    )
    tickets.create_index(
        [("account_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_handoff_account_created",
    )


def _seed_holdings(
    now: datetime,
    configured_usernames: list[str],
) -> int:
    """Make the three demo accounts' holdings deterministic.

    Only the three configured demo usernames are touched; other users'
    holdings are always preserved.
    """
    holdings = get_collection("holdings")
    demo_usernames = [
        settings.SEED_ADMIN_USERNAME,
        settings.SEED_USER_USERNAME,
        settings.SEED_USER_NO_HOLD_USERNAME,
    ]
    demo_usernames = [name for name in demo_usernames if name]

    # Demo accounts are deterministic fixtures. Clearing only these usernames
    # makes repeat runs exact (including clearing stale example holdings).
    for username in demo_usernames:
        holdings.delete_many({"username": username})

    if settings.SEED_USER_USERNAME not in configured_usernames:
        return 0

    documents: list[dict[str, object]] = []
    for code in HOLDING_CODES:
        product = FUND_BY_CODE[code]
        documents.append(
            {
                "_id": f"{settings.SEED_USER_USERNAME}:{code}",
                "username": settings.SEED_USER_USERNAME,
                "fund_code": product.fund_code,
                "product_name": product.product_name,
                "short_name": product.short_name,
                "share_class": product.share_class,
                "product_type": product.product_type,
                "risk_level": product.risk_level,
                "created_at": now,
                "updated_at": now,
            }
        )
    if documents:
        holdings.insert_many(documents)
    return len(documents)


def seed_users() -> int:
    """Seed all Phase 2 demo data; safe to call repeatedly."""
    now = datetime.now(timezone.utc)
    users = get_collection("users")

    _ensure_indexes()
    users.create_index("username", unique=True, name="uniq_username")

    specs = _demo_user_specs()
    created = 0
    configured_usernames: list[str] = []
    for username, password, role, account_id in specs:
        if not username or not password:
            print(f"[skip] {role}: seed username/password 未配置")
            continue
        configured_usernames.append(username)
        doc = {
            "username": username,
            "password_hash": hash_password(password),
            "role": role,
            "created_at": now,
        }
        try:
            result = users.update_one(
                {"username": username},
                {
                    "$setOnInsert": doc,
                    # Existing demo users receive the internal key without a
                    # password or creation-time reset.
                    "$set": {"account_id": account_id},
                },
                upsert=True,
            )
            if result.upserted_id is not None:
                created += 1
                print(f"[created] {username} (role={role})")
            else:
                print(f"[exists ] {username} (role={role}) - 未修改已有密码")
        except DuplicateKeyError:
            print(f"[exists ] {username} (role={role}) - 并发创建，未修改已有密码")

    holding_count = _seed_holdings(now, configured_usernames)
    print(
        f"seed_users 完成: users 新建 {created} 个，已存在 {len(specs) - created} 个；"
        f"demo holdings={holding_count}；db={settings.MONGO_DB_NAME}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(seed_users())
