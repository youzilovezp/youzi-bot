"""需求文档版本历史 / 在线预览 / 版本 diff 的 UI 回归。

走真实页面：登记文档（初始版本快照）→ 打开版本历史 → 登记新版本（带正文快照）
→ 自动对比（字段 + 正文按行）→ 预览正文快照。
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from playwright.sync_api import sync_playwright  # noqa: E402

from ui_testkit import (  # noqa: E402
    api,
    as_user,
    failed,
    ok,
    passed,
    seed_path,
    set_accounts,
)


def main() -> int:
    seed = json.load(open(seed_path()))
    accounts = seed["accounts"]
    set_accounts(accounts)
    project_id = seed["project"]

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        errs: list[str] = []
        page.on("console", lambda m: errs.append(m.text[:160]) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        print("\n### 1. 在需求里填文档 → 生成初始版本快照")
        as_user(page, "pm", f"/projects/{project_id}?tab=requirements")
        page.wait_for_timeout(1200)
        title = "版本验证需求"
        doc_url = "https://example.com/ver-doc"
        page.locator('button:has-text("新建需求")').first.click()
        page.wait_for_selector("#req-title", timeout=8000)
        modal = page.locator(".n-modal:visible").last
        modal.locator("#req-title").fill(title)
        modal.locator('input[aria-label="需求文档链接"]').fill(doc_url)
        modal.locator('input[aria-label="需求文档版本"]').fill("v1.0")
        modal.locator('.n-button--primary-type').click()
        page.wait_for_selector(".n-modal:visible", state="hidden", timeout=8000)
        page.wait_for_timeout(1200)
        ok(title in page.locator(".table-panel").inner_text(), "需求与其专属文档出现在需求列表")

        row = page.locator(".vxe-body--row").filter(has_text=title).first
        row.locator('button:has-text("版本")').click()
        page.wait_for_timeout(900)
        ok(page.locator(".docv-modal").count() >= 1, "版本历史弹窗打开")
        modal = page.locator(".docv-modal")
        ok("v1.0" in modal.inner_text(), "初始版本快照（v1.0）在列表里")

        print("\n### 2. 登记新版本（带正文快照）→ 旧版本不覆盖")
        page.locator("#docv-version").fill("v1.1")
        page.locator("#docv-content").fill("第一条要求：登录\n第二条要求：导出")
        page.locator("#docv-note").fill("补充导出要求")
        page.locator('button:has-text("登记新版本")').click()
        page.wait_for_timeout(1500)
        modal_text = modal.inner_text()
        ok("v1.1" in modal_text, "新版本 v1.1 出现在列表")
        ok("v1.0" in modal_text, "旧版本 v1.0 仍在列表（快照不覆盖）")

        print("\n### 3. 版本对比（默认 上一版 → 最新版）")
        ok(modal.locator(".docv-diff").count() >= 1, "自动显示版本对比")
        diff_text = modal.locator(".docv-diff").inner_text()
        ok("v1.0" in diff_text and "v1.1" in diff_text, "对比的字段变化里能看到版本号 v1.0 → v1.1")
        ok("+2 行" in diff_text or "+2" in diff_text, f"正文新增 2 行（{diff_text[:80]!r}）")
        ok(modal.locator(".docv-op--add").count() >= 2, "正文 diff 有新增行标记")
        ok("第一条要求：登录" in diff_text, "diff 正文里能看到新增内容")

        print("\n### 4. 在线预览：版本快照的正文")
        v11_row = modal.locator(".vxe-body--row").filter(has_text="v1.1").first
        v11_row.locator('button:has-text("预览")').click()
        page.wait_for_timeout(800)
        ok(modal.locator(".docv-pre").count() >= 1, "预览区显示正文快照")
        pre_text = modal.locator(".docv-pre").inner_text()
        ok("第一条要求：登录" in pre_text and "第二条要求：导出" in pre_text,
           f"预览正文内容正确（{pre_text[:40]!r}）")

        print("\n### 5. 接口落库一致")
        docs = api(f"/api/projects/{project_id}/docs", "pm")
        doc = next((d for d in docs if d["title"] == title), None)
        ok(doc is not None, "文档落库")
        ok(doc and doc.get("title") == title, "文档标题与需求同名（一对一）")
        ok(doc and doc.get("version") == "v1.1", f"文档当前版本更新为 v1.1（{doc and doc.get('version')}）")
        if doc:
            vers = api(f"/api/projects/{project_id}/docs/{doc['id']}/versions", "pm")
            ok(len(vers) == 2, f"版本快照 2 条（实际 {len(vers)}）")
            ok([v["version"] for v in vers] == ["v1.1", "v1.0"], "版本列表新的在前")

        ok(not [e for e in errs if "401" not in e],
           f"页面无 JS 异常（{[e for e in errs if '401' not in e]}）")
        ctx.close()
        b.close()

    print("\n" + "=" * 60)
    print(f"通过 {len(passed)} / 失败 {len(failed)}")
    for f in failed:
        print(f"  - {f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
