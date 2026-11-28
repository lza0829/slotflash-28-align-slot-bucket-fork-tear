"""夹具基座：每用例一座干净库 + TestClient。

SLOTFLASH_DB 必须在导入 app 之前指到临时库，否则落到开发库上。
"""
from __future__ import annotations

import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="slotflash-test-")
os.environ["SLOTFLASH_DB"] = os.path.join(_TMP, "test.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import connect  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed_if_empty  # noqa: E402

TABLES = (
    "slot_projection",
    "flash_orders",
    "boot_chain",
    "slots",
    "boards",
    "firmwares",
    "rollback_policy",
    "events",
    "settings",
)


def wipe_and_seed() -> None:
    conn = connect()
    for t in TABLES:
        conn.execute(f"DELETE FROM {t}")
    conn.commit()
    conn.close()
    seed_if_empty()


@pytest.fixture()
def client():
    wipe_and_seed()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def raw():
    """直读直写真库的旁路连接（用来给投影桶注脏、倒拨戳）。"""
    conn = connect()
    yield conn
    conn.close()
