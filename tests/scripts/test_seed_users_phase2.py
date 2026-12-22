from __future__ import annotations

from types import SimpleNamespace

from scripts import seed_users


class FakeCollection:
    def __init__(self):
        self.documents: list[dict] = []
        self.indexes: list[dict] = []

    def create_index(self, keys, **kwargs):
        self.indexes.append({"keys": keys, **kwargs})
        return kwargs.get("name", "index")

    def update_one(self, query, update, upsert=False):
        del upsert
        for document in self.documents:
            if all(document.get(k) == v for k, v in query.items()):
                document.update(update.get("$set", {}))
                return SimpleNamespace(upserted_id=None)
        document = dict(update.get("$setOnInsert", {}))
        document.update(update.get("$set", {}))
        self.documents.append(document)
        return SimpleNamespace(upserted_id=document.get("username"))

    def delete_many(self, query):
        before = len(self.documents)
        self.documents = [
            doc
            for doc in self.documents
            if not all(doc.get(k) == v for k, v in query.items())
        ]
        return SimpleNamespace(deleted_count=before - len(self.documents))

    def insert_many(self, documents):
        self.documents.extend(dict(doc) for doc in documents)
        return SimpleNamespace(inserted_ids=[doc["_id"] for doc in documents])


def test_seed_users_is_idempotent_and_seeds_holdings(monkeypatch, capsys):
    collections: dict[str, FakeCollection] = {}

    def get_collection(name: str) -> FakeCollection:
        return collections.setdefault(name, FakeCollection())

    monkeypatch.setattr(seed_users, "get_collection", get_collection)
    monkeypatch.setattr(seed_users, "hash_password", lambda value: f"hash:{value}")

    assert seed_users.seed_users() == 0
    assert seed_users.seed_users() == 0

    users = collections["users"].documents
    assert len(users) == 3
    by_name = {item["username"]: item for item in users}
    assert set(by_name) == {"admin", "user", "user2"}
    assert [by_name[name]["account_id"] for name in ("admin", "user", "user2")] == [
        "ACCT-2026-0001",
        "ACCT-2026-0002",
        "ACCT-2026-0003",
    ]
    assert all(item["password_hash"].startswith("hash:") for item in users)

    holdings = collections["holdings"].documents
    assert len(holdings) == 3
    assert all(item["username"] == "user" for item in holdings)
    assert {item["fund_code"] for item in holdings} == {"005827", "110006", "513050"}
    assert all("account_id" not in item for item in holdings)

    created_indexes = {
        (collection_name, index["name"])
        for collection_name, collection in collections.items()
        for index in collection.indexes
        if "name" in index
    }
    assert ("holdings", "uniq_holding_user_fund") in created_indexes
    assert ("handoff_tickets", "uniq_handoff_ticket_no") in created_indexes

    output = capsys.readouterr().out
    for forbidden in ("admin123", "user123", "user2123", "ACCT-2026"):
        assert forbidden not in output
