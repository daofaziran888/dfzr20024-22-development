"""扫描明细导入与数字发布刊行的端到端业务测试。

场景（题述 S1/S2）：
- S1（扫描批3）含甲册 BK-0001 第1至10页，导入前已逐页验收；
- S2（扫描批4）由同一操作员成批导入：第5页重扫新图 + 第11至15页；
- 第5页重扫替换尚无复核结果，无争议条目可先验收；
- 编辑按扫描页验收清单确认刊行范围，待验收图像不能直接刊行；
- 已刊行版本的扫描页证据快照不受后续补扫/撤回改写。
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

BOOK = "BK-0001"      # 甲册
OTHER_BOOK = "BK-0002"  # 乙册
S1_BATCH = 3
S2_BATCH = 4


def _csv(rows: list[list[str]]) -> bytes:
    header = "古籍编号,页号,图像标识,分辨率\n"
    body = "\n".join(",".join(row) for row in rows)
    return (header + body + "\n").encode("utf-8")


def _import(batch_id: int, content: bytes, filename: str = "manifest.csv", operator: str = "王磊"):
    return client.post(
        f"/api/scan/batches/{batch_id}/import",
        files={"file": (filename, content, "text/csv")},
        data={"operator": operator},
    )


def _latest_import(batch_id: int) -> dict:
    resp = client.get(f"/api/scan/batches/{batch_id}/imports")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert items, "至少应存在一次导入"
    return client.get(f"/api/scan/imports/{items[0]['id']}").json()


def _find_page(book: str, page_no: int, batch_id: int) -> dict | None:
    checklist = client.get(
        f"/api/scan/pages/checklist?古籍编号={book}&扫描批ID={batch_id}"
    ).json()
    return next((p for p in checklist["items"] if int(p["页号"]) == page_no), None)


def test_s1_seed_pages_are_all_accepted():
    """前置数据：S1 的 1 至 10 页均已验收，且来源批次保留为 S1。"""
    data = client.get(
        f"/api/scan/pages/checklist?古籍编号={BOOK}&扫描批ID={S1_BATCH}"
    ).json()
    assert data["summary"]["已验收"] == 10
    assert {int(p["页号"]) for p in data["items"]} == set(range(1, 11))
    assert all(p["批次编号"] == "S1" for p in data["items"])


def test_s2_import_accepts_new_pages_but_holds_rescan():
    """S2 导入：11-15 页无争议直接验收；第5页重扫进入待复核，不能静默替换原来源。"""
    rows = [[BOOK, str(n), f"S2-BK0001-P{n:03d}.tif", "600dpi"] for n in range(11, 16)]
    rows.insert(0, [BOOK, "5", "S2-BK0001-P005-REScan.tif", "600dpi"])
    resp = _import(S2_BATCH, _csv(rows))
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    event = data["entry"]
    assert event["成功数"] == 5          # 11-15
    assert event["待复核数"] == 1        # 第5页重扫
    assert event["失败数"] == 0
    assert event["操作员"] == "王磊"

    # 第5页同时存在两个独立版本，各自保留批次来源
    versions = client.get(f"/api/publish/eligible/{BOOK}").json()
    page5 = next(p for p in versions["pages"] if p["页号"] == 5)
    assert len(page5["可刊行版本"]) == 1
    assert page5["可刊行版本"][0]["批次编号"] == "S1"
    assert len(page5["待复核来源"]) == 1
    assert page5["待复核来源"][0]["批次编号"] == "S2"

    rescan = _find_page(BOOK, 5, S2_BATCH)
    assert rescan["status"] == "待复核"
    original = _find_page(BOOK, 5, S1_BATCH)
    assert original["status"] == "已验收"  # 原发布选择来源未被改写


def test_partial_failure_lists_line_reasons():
    """部分错误时逐行给出失败原因，其他行仍成功验收。"""
    rows = [
        [BOOK, "16", "S2-BK0001-P016.tif", "600dpi"],       # 有效
        [BOOK, "abc", "S2-BAD-PAGE.tif", "600dpi"],         # 页号非法
        [BOOK, "17", "S2-BAD-DPI.tif", "300dpi"],           # 分辨率与批次不一致
        [OTHER_BOOK, "18", "S2-WRONG-BOOK.tif", "400dpi"],  # 乙册混入甲册批次
        ["BK-NOPE", "19", "S2-NO-BOOK.tif", "600dpi"],      # 古籍不存在
    ]
    resp = _import(S2_BATCH, _csv(rows))
    event = resp.json()["entry"]
    assert event["成功数"] == 1
    assert event["失败数"] == 4
    reasons = {r["行号"]: r["失败原因"] for r in event["rows"] if r["结果"] == "失败"}
    assert any("正整数" in reasons[k] for k in reasons)
    assert any("分辨率" in reasons[k] for k in reasons)
    assert any("不属于扫描批" in reasons[k] for k in reasons)
    assert any("未在古籍登记" in reasons[k] for k in reasons)
    # 有效行确实入库
    assert _find_page(BOOK, 16, S2_BATCH)["status"] == "已验收"


def test_reupload_same_manifest_is_idempotent():
    """补传原文件不会把已成功验收的图像再新增一次。"""
    before = len(client.get(
        f"/api/scan/pages/checklist?古籍编号={BOOK}&扫描批ID={S2_BATCH}").json()["items"])
    rows = [[BOOK, str(n), f"S2-BK0001-P{n:03d}.tif", "600dpi"] for n in range(11, 16)]
    resp = _import(S2_BATCH, _csv(rows), filename="manifest-reupload.csv")
    event = resp.json()["entry"]
    assert event["跳过数"] == 5
    assert event["成功数"] == 0
    after = len(client.get(
        f"/api/scan/pages/checklist?古籍编号={BOOK}&扫描批ID={S2_BATCH}").json()["items"])
    assert after == before


def test_import_result_download_is_checkable():
    """导入结果可下载逐行验收明细 CSV。"""
    event = _latest_import(S2_BATCH)
    resp = client.get(f"/api/scan/imports/{event['id']}/download")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    text = resp.content.decode("utf-8-sig")
    assert "行号" in text and "失败原因" in text and "跳过" in text


def test_publish_request_blocked_when_only_pending_image():
    """只有待验收图像的页面不能直接刊行：在S1为第11页补扫（S1本无该页），新图待复核。"""
    rows = [[BOOK, "11", "S1-BK0001-P011-RESCAN.tif", "600dpi"]]
    _import(S1_BATCH, _csv(rows))
    pending = _find_page(BOOK, 11, S1_BATCH)
    assert pending["status"] == "待复核"

    # 新建一个没有任何来源的页 30，其待评估结论同样应受阻
    resp = client.post("/api/publish/evaluate", json={
        "古籍编号": BOOK, "刊行页号": [30],
    })
    data = resp.json()
    assert data["可否办理"] is False
    assert 30 in data["受阻页号"]
    assert "补核" in data["提示"]
    assert "不能把待验收图像直接刊行" in data["提示"]
    reason = next(d for d in data["逐页结论"] if d["页号"] == 30)["原因"]
    assert "没有任何已验收扫描页" in reason

    # 第11页仍有 S2 的已验收版本，可办理；但 S1 待复核图不会被自动采用
    ok = client.post("/api/publish/evaluate", json={
        "古籍编号": BOOK, "刊行页号": [11],
    }).json()
    assert ok["可否办理"] is True
    assert ok["逐页结论"][0]["拟采用"]["批次编号"] == "S2"


def _submit(publication_pages: list[int]) -> int:
    resp = client.post("/api/publish/submissions", json={"values": {
        "古籍编号": BOOK, "刊行页号": publication_pages,
        "文件大小": "1.8GB", "开放范围": "馆内阅览", "发布平台": "馆藏数字平台",
        "发布人": "李编辑",
    }})
    data = resp.json()
    assert data["ok"] is True
    return data["entry"]["id"]


def test_twelve_page_application_decision():
    """下一轮12页申请：5-10页用S1已验收版本、11-15用S2无争议验收页，可直接办理。"""
    pages = list(range(5, 17))  # 5..16 共12页，全部存在已验收版本
    resp = client.post("/api/publish/evaluate", json={
        "古籍编号": BOOK, "刊行页号": pages,
    })
    data = resp.json()
    assert data["可否办理"] is True
    assert data["申请页数"] == 12
    assert data["受阻页号"] == []
    # 第5页拟采用的仍是 S1 原验收来源，而非待复核的 S2 新图
    page5 = next(d for d in data["逐页结论"] if d["页号"] == 5)
    assert page5["拟采用"]["批次编号"] == "S1"


def test_submit_publication_freezes_evidence_snapshot():
    """提交刊行：冻结当时所用扫描页清单，状态为草稿，须再走确认/刊行动作。"""
    pages = list(range(5, 11))  # 编辑已选 5 至 10 页
    pub_id = _submit(pages)
    entry = client.get(f"/api/publish/{pub_id}").json()
    assert entry["刊行页数"] == 6
    assert entry["刊行页范围"] == "5-10"
    assert entry["status"] == "草稿"
    snapshot = entry["刊行证据快照"]
    assert [p["页号"] for p in snapshot["扫描页清单"]] == pages
    assert all(p["批次编号"] == "S1" for p in snapshot["扫描页清单"])


def test_history_evidence_immutable_after_withdraw_and_rescan_review():
    """补扫复核与撤回未采用来源，不能改写历史刊行版本的图像证据。"""
    pub_id = _submit(list(range(5, 11)))

    # 编辑随后把 S2 第5页重扫复核通过：出现第二个可刊行独立版本
    rescan = _find_page(BOOK, 5, S2_BATCH)
    resp = client.post(f"/api/scan_page/{rescan['id']}/actions", json={"action": "复核通过"})
    assert resp.json()["ok"] is True

    # 撤回一条未被该刊行采用的来源（S2 的第11页）
    page11 = _find_page(BOOK, 11, S2_BATCH)
    client.post(f"/api/scan_page/{page11['id']}/actions", json={"action": "撤回记录"})

    evidence = client.get(f"/api/publish/submissions/{pub_id}/evidence").json()
    frozen = evidence["冻结快照"]["扫描页清单"]
    assert all(p["验收状态"] == "已验收" for p in frozen)
    page5_frozen = next(p for p in frozen if p["页号"] == 5)
    assert page5_frozen["批次编号"] == "S1"          # 历史刊行仍指向 S1
    assert page5_frozen["图像标识"] == "S1-BK0001-P005.tif"
    assert evidence["当前对照"]                       # 附当前状态对照但不改写快照
    assert all(c["证据是否被改写"] is False for c in evidence["当前对照"])

    # 复核通过后第5页确有两个独立可刊行版本，编辑须显式选择，系统不静默替换
    catalog = client.get(f"/api/publish/eligible/{BOOK}").json()
    page5 = next(p for p in catalog["pages"] if p["页号"] == 5)
    assert len(page5["可刊行版本"]) == 2


def test_withdrawn_review_is_terminal_and_blocked_from_publish():
    """复核驳回为终态；被驳回的重扫图不能刊行，同页已验收来源不受影响。"""
    # 第20页在 S2 已有一份验收来源；改在 S1 为同页导入重扫替换图（跨批次保留双来源）
    rows = [[BOOK, "20", "S2-BK0001-P020.tif", "600dpi"]]
    _import(S2_BATCH, _csv(rows))
    assert _find_page(BOOK, 20, S2_BATCH)["status"] == "已验收"

    rows2 = [[BOOK, "20", "S1-BK0001-P020-RESCAN.tif", "600dpi"]]
    _import(S1_BATCH, _csv(rows2))
    rescan = _find_page(BOOK, 20, S1_BATCH)
    assert rescan["status"] == "待复核"
    client.post(f"/api/scan_page/{rescan['id']}/actions", json={"action": "复核驳回"})
    again = client.post(f"/api/scan_page/{rescan['id']}/actions", json={"action": "复核通过"})
    assert again.json()["ok"] is False
    assert "终态" in again.json()["message"]

    # 驳回后第20页仍可凭 S2 已验收来源刊行；被驳回来源不会进入可刊行版本
    catalog = client.get(f"/api/publish/eligible/{BOOK}").json()
    page20 = next(p for p in catalog["pages"] if p["页号"] == 20)
    assert len(page20["可刊行版本"]) == 1
    assert page20["可刊行版本"][0]["批次编号"] == "S2"
    assert all(v["状态"] != "已撤回" for v in page20["可刊行版本"])


def test_missing_column_rejected():
    """清单缺少必填列时整单拒绝并提示。"""
    content = "古籍编号,页号,分辨率\nBK-0001,21,600dpi\n".encode("utf-8")
    resp = _import(S2_BATCH, content)
    assert resp.json()["ok"] is False
    assert "图像标识" in resp.json()["message"]


def test_duplicate_page_inside_one_manifest_fails():
    """同一清单内同页重复登记，第二行失败。"""
    rows = [
        [BOOK, "22", "S2-BK0001-P022-A.tif", "600dpi"],
        [BOOK, "22", "S2-BK0001-P022-B.tif", "600dpi"],
    ]
    event = _import(S2_BATCH, _csv(rows)).json()["entry"]
    assert event["成功数"] == 1
    assert event["失败数"] == 1
