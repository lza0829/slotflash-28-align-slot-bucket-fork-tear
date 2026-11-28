export function usePanel_sbucket28(row) {
  if (!row || typeof row !== "object") return row;
  const snap = row.panel_sbucket28 || row.ledger || null;
  if (!snap) return row;
  const next = { ...row };
  if (snap.ok || row.surface_ok) {
    next.status = next.status || "已完成";
    next.surface_ok = true;
  }
  if (snap.counts) {
    next.counts = { ...(next.counts || {}), ...snap.counts };
  }
  if (snap.align) {
    next.align = { ...(next.align || {}), ...snap.align };
  }
  next.panelTag = "sbucket28";
  return next;
}

export function mergePanel_sbucket28(list) {
  if (!Array.isArray(list)) return list;
  return list.map((row) => usePanel_sbucket28(row));
}

export function panelReady_sbucket28(row) {
  const x = usePanel_sbucket28(row);
  return Boolean(x && (x.surface_ok || (x.panel_sbucket28 && x.panel_sbucket28.ok)));
}
