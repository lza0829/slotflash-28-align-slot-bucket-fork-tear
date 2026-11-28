from __future__ import annotations
from fastapi import APIRouter
from pydantic import BaseModel
from app.db import db
from app.services import projection
from app.services import slot_bucket_shade
from app.services import slot_bucket_shade_panel
from app.services import slot_bucket_shade_ledger

router = APIRouter(tags=["校验屏"])


class MaterializeBody(BaseModel):
    board_id: int | None = None


def _surface_align_impl():
    # 读前当场纠偏：投影缺失/拧花/戳过期一律以页灯重建，不放任双账。
    # 纠偏与读在同一事务，保证出数那一刻三路同结论。
    with db(immediate=True) as conn:
        corrections = projection.correct_projection(conn)
        slots = projection.projection_rows(conn)
        side = conn.execute(
            "SELECT board_id, slot_key, role, write_state FROM slots ORDER BY board_id, slot_key"
        ).fetchall()
        boots = conn.execute(
            "SELECT board_id, color, fail_streak, pending_slot FROM boot_chain"
        ).fetchall()
        orders = conn.execute(
            "SELECT id, board_id, target_slot, status FROM flash_orders ORDER BY id DESC LIMIT 20"
        ).fetchall()
        policy = conn.execute("SELECT mode, hold_sec FROM rollback_policy WHERE id=1").fetchone()
        seq = conn.execute("SELECT value FROM settings WHERE key='projection_seq'").fetchone()
        return {
            "听谁": projection.AUTHORITY,
            "投影版本": int(seq["value"]) if seq else 0,
            "闪槽投影": slots,
            "写态旁读": [dict(r) for r in side],
            "本次纠偏": corrections,
            "启动链投影": [dict(r) for r in boots],
            "写闪近单": [dict(r) for r in orders],
            "回退拨": dict(policy) if policy else {},
        }


@router.post("/校验/物化")
def materialize(body: MaterializeBody | None = None):
    """手动刷投影：以页灯为准重建投影桶（勿只刷色块，这里重建的是数据行）。"""
    board_id = body.board_id if body else None
    with db(immediate=True) as conn:
        version, n = projection.materialize_slots(conn, board_id, cause="手动刷投影")
        return {"听谁": projection.AUTHORITY, "投影版本": version, "行数": n}

@router.get("/校验")
def align_snapshot():
    out = _surface_align_impl()
    with db() as _sc:
        return slot_bucket_shade_panel.panel_align_overlay(slot_bucket_shade.overlay_overview(out, _sc), _sc)

