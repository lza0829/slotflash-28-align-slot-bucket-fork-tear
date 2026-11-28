"""闪槽投影：真源决策与物化/纠偏。

真源决策（动工前写死，全局只此一种，见 docs/闪槽投影真源.md）：

    投影听页灯 —— slots 表的角色与写态是唯一真源；
    校验屏投影桶是物化副本，必须跟页同步，不得长期自说自话。

被否的另一臂（以物化投影戳为准、页只是缓存）不采用。
两臂取舍在对照场景下分开可核：页空闲而投影记现运行时听页；
投影戳过期时重建投影、页灯不被回写。
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from app.services.common import now_iso

AUTHORITY = "页灯"  # 投影听谁：全局唯一口径，写死，勿在物化时再选型

DEFAULT_TTL_SEC = 30


def stamp_ttl_sec(conn) -> int:
    row = conn.execute("SELECT value FROM settings WHERE key='projection_ttl_sec'").fetchone()
    return int(row["value"]) if row else DEFAULT_TTL_SEC


def _next_stamp_version(conn) -> int:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES ('projection_seq', '0') ON CONFLICT(key) DO NOTHING"
    )
    conn.execute(
        "UPDATE settings SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT) WHERE key='projection_seq'"
    )
    return int(conn.execute("SELECT value FROM settings WHERE key='projection_seq'").fetchone()["value"])


def _event(conn, kind: str, ref: str, detail: str, at: str) -> None:
    conn.execute(
        "INSERT INTO events(kind, ref, detail, at) VALUES (?,?,?,?)",
        (kind, ref, detail, at),
    )


def materialize_slots(conn, board_id: int | None = None, cause: str = "手动刷投影") -> tuple[int, int]:
    """以页灯为准重建投影桶。必须在调用方事务内调用，与角色/写态改写同事务成败。

    返回 (投影版本, 物化行数)。
    """
    version = _next_stamp_version(conn)
    ts = now_iso()
    sql = """
        INSERT INTO slot_projection(board_id, slot_key, role, write_state, boot_color, stamp_version, stamped_at)
        SELECT board_id, slot_key, role, write_state, boot_color, ?, ?
        FROM slots {where}
        ON CONFLICT(board_id, slot_key) DO UPDATE SET
          role=excluded.role, write_state=excluded.write_state, boot_color=excluded.boot_color,
          stamp_version=excluded.stamp_version, stamped_at=excluded.stamped_at
    """
    if board_id is None:
        # WHERE 1 不是摆设：INSERT..SELECT 后接 ON CONFLICT 时，
        # 没有 WHERE 的话解析器会把 ON 当成 JOIN 条件而报错
        conn.execute(sql.format(where="WHERE 1"), (version, ts))
        # 全量物化时清掉已不存在槽位的孤儿投影，不留双账
        conn.execute(
            """
            DELETE FROM slot_projection
            WHERE NOT EXISTS (
              SELECT 1 FROM slots s
              WHERE s.board_id = slot_projection.board_id AND s.slot_key = slot_projection.slot_key
            )
            """
        )
        n = conn.execute("SELECT COUNT(*) AS c FROM slot_projection").fetchone()["c"]
        scope = "全部板"
    else:
        conn.execute(sql.format(where="WHERE board_id = ?"), (version, ts, board_id))
        n = conn.execute(
            "SELECT COUNT(*) AS c FROM slot_projection WHERE board_id=?", (board_id,)
        ).fetchone()["c"]
        scope = f"board-{board_id}"
    _event(conn, "投影物化", scope, f"听谁={AUTHORITY} 诱因={cause} 版本=v{version} 行数={n}", ts)
    return version, n


def find_divergent(conn) -> list[dict]:
    """找出投影桶里缺失、拧花（与页灯角色/写态/灯色不符）或戳过期的行。"""
    ttl = stamp_ttl_sec(conn)
    threshold = (datetime.now(timezone.utc) - timedelta(seconds=ttl)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        """
        SELECT s.board_id, s.slot_key, s.role, s.write_state, s.boot_color,
               p.role AS p_role, p.write_state AS p_write_state, p.boot_color AS p_boot_color,
               p.stamp_version AS p_version, p.stamped_at AS p_stamped_at
        FROM slots s
        LEFT JOIN slot_projection p
          ON p.board_id = s.board_id AND p.slot_key = s.slot_key
        ORDER BY s.board_id, s.slot_key
        """
    ).fetchall()
    bad = []
    for r in rows:
        causes = []
        if r["p_role"] is None:
            causes.append("缺失")
        else:
            if (r["p_role"], r["p_write_state"], r["p_boot_color"]) != (
                r["role"], r["write_state"], r["boot_color"]
            ):
                causes.append("拧花")
            if r["p_stamped_at"] < threshold:
                causes.append("戳过期")
        if causes:
            bad.append({**dict(r), "causes": causes})
    return bad


def correct_projection(conn) -> list[dict]:
    """当场纠偏：以页灯重建发散行并留痕。返回本次纠偏记录。"""
    bad = find_divergent(conn)
    if not bad:
        return []
    version = _next_stamp_version(conn)
    ts = now_iso()
    corrections = []
    for r in bad:
        conn.execute(
            """
            INSERT INTO slot_projection(board_id, slot_key, role, write_state, boot_color, stamp_version, stamped_at)
            VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(board_id, slot_key) DO UPDATE SET
              role=excluded.role, write_state=excluded.write_state, boot_color=excluded.boot_color,
              stamp_version=excluded.stamp_version, stamped_at=excluded.stamped_at
            """,
            (r["board_id"], r["slot_key"], r["role"], r["write_state"], r["boot_color"], version, ts),
        )
        old = (
            "缺失"
            if r["p_role"] is None
            else f"{r['p_role']}/{r['p_write_state']}/{r['p_boot_color']}@v{r['p_version']}"
        )
        new = f"{r['role']}/{r['write_state']}/{r['boot_color']}@v{version}"
        detail = (
            f"听谁={AUTHORITY} 诱因={'/'.join(r['causes'])} "
            f"{r['board_id']}/{r['slot_key']} 桶[{old}] → 页[{new}]"
        )
        _event(conn, "投影纠偏", f"slot-{r['board_id']}-{r['slot_key']}", detail, ts)
        corrections.append(
            {
                "board_id": r["board_id"],
                "slot_key": r["slot_key"],
                "诱因": r["causes"],
                "桶旧": old,
                "页新": new,
                "版本": version,
            }
        )
    return corrections


def projection_rows(conn) -> list[dict]:
    """读投影桶（供校验屏出数）。调用前应先 correct_projection。"""
    rows = conn.execute(
        """
        SELECT p.board_id, b.name AS board_name, p.slot_key, p.role, p.write_state,
               p.boot_color, b.active_slot, p.stamp_version, p.stamped_at
        FROM slot_projection p
        JOIN boards b ON b.id = p.board_id
        ORDER BY p.board_id, p.slot_key
        """
    ).fetchall()
    return [dict(r) for r in rows]


def apply_role_change(conn, board_id: int, slot_key: str, role: str) -> dict:
    """手改角色灯：改真源 + 同事务物化投影 + 留痕。必须在调用方事务内调用。"""
    slot = conn.execute(
        "SELECT * FROM slots WHERE board_id=? AND slot_key=?", (board_id, slot_key)
    ).fetchone()
    old_role = slot["role"]
    ts = now_iso()
    if role == "现运行":
        conn.execute(
            "UPDATE slots SET role=? WHERE board_id=? AND slot_key!=?", ("空闲", board_id, slot_key)
        )
        conn.execute("UPDATE boards SET active_slot=? WHERE id=?", (slot_key, board_id))
    conn.execute(
        "UPDATE slots SET role=? WHERE board_id=? AND slot_key=?", (role, board_id, slot_key)
    )
    version, _ = materialize_slots(conn, board_id, cause="角色改写")
    _event(
        conn,
        "角色改写",
        f"slot-{board_id}-{slot_key}",
        f"听谁={AUTHORITY} {old_role} → {role} 投影=v{version}",
        ts,
    )
    return dict(
        conn.execute(
            "SELECT * FROM slots WHERE board_id=? AND slot_key=?", (board_id, slot_key)
        ).fetchone()
    )
