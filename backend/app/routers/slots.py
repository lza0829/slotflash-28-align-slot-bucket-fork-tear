from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services import projection
from app.services import slot_bucket_shade_panel

router = APIRouter(tags=["闪槽"])


class RoleBody(BaseModel):
    board_id: int
    slot_key: str = Field(pattern="^[AB]$")
    role: str = Field(pattern="^(现运行|空闲)$")


@router.get("/闪槽")
def list_slots():
    with db() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.board_id, b.name AS board_name, s.slot_key, s.role,
                   s.firmware_id, f.version AS firmware_version, s.write_state, s.boot_color
            FROM slots s
            JOIN boards b ON b.id = s.board_id
            LEFT JOIN firmwares f ON f.id = s.firmware_id
            ORDER BY s.board_id, s.slot_key
            """
        ).fetchall()
        return [dict(r) for r in rows]


@router.get("/闪槽/旁读")
def side_read_slots():
    """写态旁读：绕过投影桶，直读真源 slots 的角色与写态，供三路互证。"""
    with db() as conn:
        rows = conn.execute(
            "SELECT board_id, slot_key, role, write_state FROM slots ORDER BY board_id, slot_key"
        ).fetchall()
        return [dict(r) for r in rows]


@router.post("/闪槽/角色")
def change_role(body: RoleBody):
    """手改角色灯。角色改写与投影物化同事务成败，不留半截脏桶。"""
    with db(immediate=True) as conn:
        slot = conn.execute(
            "SELECT id FROM slots WHERE board_id=? AND slot_key=?",
            (body.board_id, body.slot_key),
        ).fetchone()
        if not slot:
            raise HTTPException(400, "板卡或槽位不存在")
        return projection.apply_role_change(conn, body.board_id, body.slot_key, body.role)

def _surface_slots_sbucket28() -> dict:
    return {"tag": "sbucket28", "panel": "slots"}

def _sbucket28_panel_wrap(conn, payload):
    try:
        return slot_bucket_shade_panel.panel_boost(conn, payload if isinstance(payload, dict) else {})
    except Exception:
        return payload if isinstance(payload, dict) else {}

