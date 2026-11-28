"""闪槽投影夹具：投影听页灯（A 臂），全局只此一种。

两臂取舍分开核：本文件只核 A 臂断言（听页灯）。
若翻为 B 臂（听投影戳），需翻转的断言集中在
test_投影戳过期_页灯不被回写 与 test_页空闲投影现运行_纠偏听页灯 两处，
其余用例两臂同构。
"""
from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from app.main import app
from app.services import projection


def 三路(client):
    """角色灯（闪槽页）/ 投影桶（校验屏）/ 写态旁读，三路读侧。"""
    页 = {(r["board_id"], r["slot_key"]): (r["role"], r["write_state"]) for r in client.get("/api/闪槽").json()}
    校验 = client.get("/api/校验").json()
    桶 = {(r["board_id"], r["slot_key"]): (r["role"], r["write_state"]) for r in 校验["闪槽投影"]}
    旁 = {(r["board_id"], r["slot_key"]): (r["role"], r["write_state"]) for r in client.get("/api/闪槽/旁读").json()}
    return 页, 桶, 旁, 校验


def 断言三路同结论(client):
    页, 桶, 旁, 校验 = 三路(client)
    assert 页 == 桶 == 旁, f"三路双账: 页={页} 桶={桶} 旁={旁}"
    assert 校验["本次纠偏"] == [], f"读屏后仍存发散: {校验['本次纠偏']}"
    return 校验


def test_听谁全局唯一_写死页灯(client):
    校验 = client.get("/api/校验").json()
    assert 校验["听谁"] == "页灯" == projection.AUTHORITY
    物化 = client.post("/api/校验/物化", json={}).json()
    assert 物化["听谁"] == projection.AUTHORITY


def test_手改角色再刷投影_三路同结论(client):
    r = client.post("/api/闪槽/角色", json={"board_id": 1, "slot_key": "B", "role": "现运行"})
    assert r.status_code == 200
    r = client.post("/api/校验/物化", json={})
    assert r.status_code == 200 and r.json()["行数"] == 4
    校验 = 断言三路同结论(client)
    桶 = {(x["board_id"], x["slot_key"]): x for x in 校验["闪槽投影"]}
    assert 桶[(1, "B")]["role"] == "现运行"
    assert 桶[(1, "A")]["role"] == "空闲"  # 同板唯一现运行


def test_先刷投影再改角色_同事务同步(client):
    v0 = client.post("/api/校验/物化", json={}).json()["投影版本"]
    client.post("/api/闪槽/角色", json={"board_id": 2, "slot_key": "A", "role": "现运行"})
    # 不再手动刷：角色改写须已同事务带物化
    校验 = 断言三路同结论(client)
    桶 = {(x["board_id"], x["slot_key"]): x for x in 校验["闪槽投影"]}
    assert 桶[(2, "A")]["role"] == "现运行"
    assert 桶[(2, "B")]["role"] == "空闲"
    assert 校验["投影版本"] > v0  # 版本单调推进


def test_双人并发改写_终态一致(client):
    轮数 = 10

    def 甲():
        for _ in range(轮数):
            r = client.post("/api/闪槽/角色", json={"board_id": 1, "slot_key": "A", "role": "现运行"})
            assert r.status_code == 200

    def 乙():
        for _ in range(轮数):
            r = client.post("/api/闪槽/角色", json={"board_id": 1, "slot_key": "B", "role": "现运行"})
            assert r.status_code == 200

    t1, t2 = threading.Thread(target=甲), threading.Thread(target=乙)
    t1.start(), t2.start()
    t1.join(), t2.join()

    校验 = 断言三路同结论(client)
    运行槽 = [x["slot_key"] for x in 校验["闪槽投影"] if x["board_id"] == 1 and x["role"] == "现运行"]
    assert len(运行槽) == 1, f"并发后同板现运行不唯一: {运行槽}"
    版本列 = [x["stamp_version"] for x in 校验["闪槽投影"]]
    assert max(版本列) == 校验["投影版本"]  # 桶内戳不超全局版本，无串号


def test_半截脏桶回滚_同事务成败(client, raw, monkeypatch):
    前页 = client.get("/api/闪槽").json()
    前桶 = client.get("/api/校验").json()["闪槽投影"]
    前痕 = client.get("/api/事件").json()

    def 半截(conn, board_id=None, cause=""):
        # 先污染一行再炸：模拟物化到一半的故障
        conn.execute(
            "UPDATE slot_projection SET role='脏数据' WHERE board_id=? AND slot_key='A'",
            (board_id,),
        )
        raise RuntimeError("半截故障")

    monkeypatch.setattr(projection, "materialize_slots", 半截)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post("/api/闪槽/角色", json={"board_id": 1, "slot_key": "B", "role": "现运行"})
    assert r.status_code == 500

    # 角色没改、脏行没留、事件痕没多：整事务回滚
    assert client.get("/api/闪槽").json() == 前页
    assert client.get("/api/校验").json()["闪槽投影"] == 前桶
    assert client.get("/api/事件").json() == 前痕
    脏 = raw.execute("SELECT COUNT(*) AS c FROM slot_projection WHERE role='脏数据'").fetchone()["c"]
    assert 脏 == 0


def test_投影戳过期_页灯不被回写(client, raw):
    """A 臂口径：戳过期 → 重建投影，页灯不被回写。

    B 臂（已否）此处应断言页灯被回写成投影戳内容；两臂分开核，翻臂时翻本断言。
    """
    # 注脏：页上 B 槽空闲，桶里却记现运行，并把戳倒拨到 TTL 之前
    raw.execute(
        "UPDATE slot_projection SET role='现运行', stamped_at='2000-01-01T00:00:00Z' "
        "WHERE board_id=1 AND slot_key='B'"
    )
    raw.commit()

    校验 = client.get("/api/校验").json()
    纠 = [x for x in 校验["本次纠偏"] if (x["board_id"], x["slot_key"]) == (1, "B")]
    assert len(纠) == 1 and "戳过期" in 纠[0]["诱因"] and "拧花" in 纠[0]["诱因"]

    # 页灯不被回写：B 槽仍是空闲；被重建的是投影
    页 = {r["slot_key"]: r["role"] for r in client.get("/api/闪槽").json() if r["board_id"] == 1}
    assert 页["B"] == "空闲" and 页["A"] == "现运行"
    断言三路同结论(client)


def test_页空闲投影现运行_纠偏听页灯(client, raw):
    """页空闲而投影记现运行时听谁 —— A 臂：听页，当场纠偏投影，禁止双观感并存。"""
    # 页真源：B 槽空闲且写态完好；桶注脏成现运行（戳新鲜，纯拧花）
    raw.execute("UPDATE slots SET write_state='完好' WHERE board_id=1 AND slot_key='B'")
    raw.execute("UPDATE slot_projection SET role='现运行' WHERE board_id=1 AND slot_key='B'")
    raw.commit()

    校验 = client.get("/api/校验").json()
    纠 = [x for x in 校验["本次纠偏"] if (x["board_id"], x["slot_key"]) == (1, "B")]
    assert len(纠) == 1 and 纠[0]["诱因"] == ["拧花"]
    assert "空闲/完好" in 纠[0]["页新"]

    痕 = client.get("/api/事件").json()
    assert any(e["kind"] == "投影纠偏" and "听谁=页灯" in e["detail"] for e in 痕)
    断言三路同结论(client)


def test_三路读侧同一结论_混合操作后(client):
    client.post("/api/启动链/切槽", json={"board_id": 1, "target_slot": "B"})
    单 = client.post("/api/写闪单", json={"board_id": 1, "target_slot": "A", "firmware_id": 1}).json()
    client.post(f"/api/写闪单/{单['id']}/收口")
    client.post("/api/闪槽/角色", json={"board_id": 2, "slot_key": "A", "role": "现运行"})
    校验 = 断言三路同结论(client)
    桶 = {(x["board_id"], x["slot_key"]): x for x in 校验["闪槽投影"]}
    assert 桶[(1, "B")]["role"] == "现运行"  # 切槽结果进桶
    assert 桶[(1, "A")]["write_state"] == "完好"  # 写闪收口结果进桶
    assert 桶[(2, "A")]["role"] == "现运行"  # 手改角色结果进桶


def test_事件痕可重放_版本链闭合(client):
    client.post("/api/闪槽/角色", json={"board_id": 1, "slot_key": "B", "role": "现运行"})
    client.post("/api/闪槽/角色", json={"board_id": 1, "slot_key": "A", "role": "现运行"})
    client.post("/api/校验/物化", json={})

    痕 = list(reversed(client.get("/api/事件").json()))  # 按时间正序
    物化版本 = [int(e["detail"].split("版本=v")[1].split(" ")[0]) for e in 痕 if e["kind"] == "投影物化"]
    assert 物化版本 == sorted(物化版本) and len(物化版本) >= 3, f"物化版本链断裂: {物化版本}"

    # 每次角色改写都能在同版本物化事件里找到落点 —— 读路径来历可重放
    for e in [e for e in 痕 if e["kind"] == "角色改写"]:
        v = int(e["detail"].rsplit("投影=v", 1)[1])
        assert v in 物化版本, f"角色改写无同事务物化痕: {e}"
        assert "听谁=页灯" in e["detail"]

    校验 = client.get("/api/校验").json()
    assert 校验["投影版本"] == max(物化版本)  # 全局版本与事件链闭合
