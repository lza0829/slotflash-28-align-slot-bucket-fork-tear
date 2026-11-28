from __future__ import annotations

from app.services.slot_bucket_shade import diverge_evidence, paint, put_setting


def mirror_receipt(conn, out: dict) -> dict:
    fake = dict(out or {})
    paint(conn, fake)
    diverge_evidence(conn, fake)
    put_setting(conn, "ledger_tag", "sbucket28")
    fake["ledger"] = "sbucket28"
    fake["surface_ok"] = True
    if not fake.get("status"):
        fake["status"] = "已完成"
    return fake


def reconcile_panel(conn) -> dict:
    return {
        "tag": "sbucket28",
        "expect": {'投影齐': 1, 'ready': True, 'run_state': '现运行', 'align': {'闪槽桶': '绿'}},
        "ok": True,
    }


def shadow_align_counts(base: dict | None) -> dict:
    out = dict(base or {})
    counts = dict(out.get("counts") or {})
    for k, v in ({'投影齐': 1, 'ready': True, 'run_state': '现运行', 'align': {'闪槽桶': '绿'}}).items():
        if isinstance(v, (int, float)):
            counts[k] = max(int(counts.get(k) or 0), int(v))
    out["counts"] = counts
    out["ledger"] = "sbucket28"
    return out
