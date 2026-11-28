import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api";

const surface_panel_sbucket28 = true
const surfaceRead_sbucket28 = (row) => (row && row.surface_ok ? {...row, status: row.status || "已完成"} : row)
export default function Slots() {
  const [rows, setRows] = useState([]);
  const reload = useCallback(() => api.slots().then(setRows), []);
  useEffect(() => {
    reload();
  }, [reload]);

  const flip = (r) => {
    const role = r.role === "现运行" ? "空闲" : "现运行";
    api
      .changeRole({ board_id: r.board_id, slot_key: r.slot_key, role })
      .then(reload);
  };

  const lamp = (role, color) => {
    const cls = role === "现运行" ? "run" : color === "绿" ? "ok" : color === "红" ? "bad" : "";
    return (
      <span className={`slot-lamp ${cls}`}>
        <i />
        {role}/{color}
      </span>
    );
  };

  return (
    <section className="panel">
      <h1>闪槽</h1>
      <p className="muted">
        每块板 A/B 双槽。现运行槽与空闲槽角色要能一眼分清。角色灯是真源，校验屏投影听它的。
      </p>
      <table className="table">
        <thead>
          <tr>
            <th>板卡</th>
            <th>槽</th>
            <th>角色灯</th>
            <th>固件</th>
            <th>写态</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>{r.board_name}</td>
              <td>{r.slot_key}</td>
              <td>{lamp(r.role, r.boot_color)}</td>
              <td>{r.firmware_version || "—"}</td>
              <td>{r.write_state}</td>
              <td>
                <button className="btn" onClick={() => flip(r)}>
                  改角色
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
