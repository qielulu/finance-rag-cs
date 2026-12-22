from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from utils import mongo_utils
from web.common.auth import CurrentUser, get_optional_user, require_user
from web.query_server.main import create_app


def _matches(document: dict[str, Any], query: dict[str, Any] | None) -> bool:
    if not query:
        return True
    return all(document.get(key) == value for key, value in query.items())


def _project(document: dict[str, Any], projection: dict[str, int] | None) -> dict[str, Any]:
    if projection is None:
        return copy.deepcopy(document)
    included = {key for key, flag in projection.items() if flag and key != "_id"}
    result = {key: copy.deepcopy(document[key]) for key in included if key in document}
    if projection.get("_id", 1) and "_id" in document:
        result["_id"] = copy.deepcopy(document["_id"])
    return result


class FakeCursor:
    def __init__(self, documents: list[dict[str, Any]], projection: dict[str, int] | None):
        self._documents = documents
        self._projection = projection
        self._sort_spec: list[tuple[str, int]] = []

    def sort(self, fields: Any, direction: int | None = None):
        if isinstance(fields, str):
            self._sort_spec = [(fields, int(direction or 1))]
        else:
            self._sort_spec = [(str(name), int(order)) for name, order in fields]
        return self

    def _ordered(self) -> list[dict[str, Any]]:
        documents = copy.deepcopy(self._documents)
        for field, direction in reversed(self._sort_spec):
            documents.sort(
                key=lambda item: item.get(field),
                reverse=direction < 0,
            )
        return documents

    def __iter__(self):
        for document in self._ordered():
            yield _project(document, self._projection)


class FakeUpdateResult:
    def __init__(self, matched_count: int):
        self.matched_count = matched_count
        self.modified_count = matched_count


class FakeDeleteResult:
    def __init__(self, deleted_count: int):
        self.deleted_count = deleted_count


class FakeCollection:
    def __init__(self):
        self.documents: list[dict[str, Any]] = []
        self.indexes: list[dict[str, Any]] = []

    def create_index(self, keys: Any, **kwargs: Any):
        self.indexes.append({"keys": keys, **kwargs})
        return kwargs.get("name")

    def find(self, query: dict[str, Any] | None = None, projection: dict[str, int] | None = None):
        selected = [doc for doc in self.documents if _matches(doc, query)]
        return FakeCursor(selected, projection)

    def find_one(self, query: dict[str, Any] | None = None, projection: dict[str, int] | None = None):
        for document in self.documents:
            if _matches(document, query):
                return _project(document, projection)
        return None

    def insert_one(self, document: dict[str, Any]):
        self.documents.append(copy.deepcopy(document))
        return document

    def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        return_document: Any = False,
    ):
        del return_document
        for index, document in enumerate(self.documents):
            if _matches(document, query):
                updated = copy.deepcopy(document)
                for key, value in update.get("$set", {}).items():
                    updated[key] = copy.deepcopy(value)
                for key, value in update.get("$inc", {}).items():
                    updated[key] = updated.get(key, 0) + value
                self.documents[index] = copy.deepcopy(updated)
                return copy.deepcopy(updated)
        return None

    def delete_one(self, query: dict[str, Any]):
        for index, document in enumerate(self.documents):
            if _matches(document, query):
                self.documents.pop(index)
                return FakeDeleteResult(1)
        return FakeDeleteResult(0)

    def delete_many(self, query: dict[str, Any]):
        before = len(self.documents)
        self.documents = [doc for doc in self.documents if not _matches(doc, query)]
        return FakeDeleteResult(before - len(self.documents))


class FakeDatabase(dict[str, FakeCollection]):
    def get_collection(self, name: str) -> FakeCollection:
        if name not in self:
            self[name] = FakeCollection()
        return self[name]


@pytest.fixture
def database(monkeypatch) -> FakeDatabase:
    db = FakeDatabase()
    monkeypatch.setattr(mongo_utils, "get_collection", db.get_collection)
    return db


@pytest.fixture
def make_client(database: FakeDatabase):
    clients: list[TestClient] = []

    def factory(user: CurrentUser | None = None) -> TestClient:
        app = create_app(startup_checks=False)
        if user is not None:
            app.dependency_overrides[require_user] = lambda: user
            app.dependency_overrides[get_optional_user] = lambda: user
        else:
            app.dependency_overrides[get_optional_user] = lambda: None
        client = TestClient(app)
        clients.append(client)
        return client

    yield factory
    for client in clients:
        client.close()


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in re.split(r"\r?\n\r?\n", body.strip()):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].lstrip())
        assert data_lines, f"SSE frame has no data: {block!r}"
        events.append((event_name, json.loads("\n".join(data_lines))))
    return events


@pytest.fixture
def alice() -> CurrentUser:
    return CurrentUser(username="alice", role="user")


@pytest.fixture
def admin() -> CurrentUser:
    return CurrentUser(username="admin", role="admin")


def collection_documents(database: FakeDatabase, name: str) -> list[dict[str, Any]]:
    return database.get_collection(name).documents


def user_headers() -> dict[str, str]:
    # Authentication is injected with FastAPI dependency overrides in unit tests.
    return {}
