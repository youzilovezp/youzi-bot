"""C7：看板 / 表格 / 弹窗三处的动作语义一致。

锁三件事：
  1. 同一个状态下，看板卡片与详情弹窗给出的**动作集合**一致
  2. 终态不给死按钮：看板与弹窗说同一句事实（`terminalNote`）
  3. 表格行内不做状态流转（只留「撤销」这个审计动作）——处理动作统一进弹窗；
     三处都不再有「改状态…」这类重复的下拉

为什么要有这条：三处各写各的动作时，语义必然漂移。
2026-12 改版（板栗看板式三视图）后，表格行点开就是详情弹窗，
行内再放一组流转按钮等于同一决策两套入口，所以行内只留「撤销」。
三处共用 `frontend/src/followUpState.js` 的 `actionsFor` / `terminalNote`。
"""

import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_browser import launch_browser  # noqa: E402
from ui_testkit import as_user  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5173")

FAILS = []
PASSES = []


def ok(cond, name, detail=""):
    (PASSES if cond else FAILS).append(name)
    mark = "✅" if cond else "❌"
    print(f"  {mark} {name}" + (f"（{detail}）" if detail else ""))


BOARD_JS = """
() => {
  const out = []
  for (const c of document.querySelectorAll('.bl-col[data-col]')) {
    const state = c.getAttribute('data-col')
    const card = c.querySelector('.bl-card')
    if (!card) continue
    const acts = [...card.querySelectorAll('.bl-card-act')]
      .map(b => b.textContent.trim()).filter(Boolean)
    const note = card.querySelector('.bl-card-note')?.textContent.trim() || ''
    out.push({ state, acts, note })
  }
  return out
}
"""

TABLE_JS = """
() => {
  const out = []
  for (const r of document.querySelectorAll('.bl-row')) {
    const acts = [...r.querySelectorAll('button')]
      .map(b => b.textContent.trim()).filter(Boolean)
    out.push({ acts })
  }
  return out
}
"""

MODAL_JS = """
() => {
  const foot = document.querySelector('.fu-foot')
  if (!foot) return null
  return {
    status: document.querySelector('.fu-status')?.textContent.trim() || '',
    note: foot.querySelector('.fu-muted')?.textContent.trim() || '',
    acts: [...foot.querySelectorAll('button')].map(b => b.textContent.trim()).filter(Boolean),
  }
}
"""


def main():
    with sync_playwright() as pw:
        br = launch_browser(pw)
        pg = br.new_page(viewport={"width": 1440, "height": 900})
        as_user(pg, "lead", "/board?view=board")
        pg.wait_for_selector(".bl-card", timeout=15000)
        board = pg.evaluate(BOARD_JS)

        # 逐个状态打开详情弹窗：点该列第一张卡的标题按钮
        modals = {}
        for b in board:
            st = b["state"]
            if st in modals:
                continue
            sel = f'.bl-col[data-col="{st}"] .bl-card .bl-card-title'
            if not pg.locator(sel).count():
                continue
            pg.locator(sel).first.click()
            pg.wait_for_selector(".fu-foot", timeout=8000)
            pg.wait_for_timeout(250)
            modals[st] = pg.evaluate(MODAL_JS)
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(250)

        # 表格视图：行内动作
        pg.goto(f"{UI}/board?view=table")
        pg.wait_for_selector(".bl-row", timeout=15000)
        table = pg.evaluate(TABLE_JS)

        board_by_state = {b["state"]: b for b in board}

        print("\n=== 1. 看板与弹窗动作集合一致 ===")
        for st in sorted(set(board_by_state) | set(modals)):
            b = board_by_state.get(st, {})
            m = modals.get(st) or {}
            if not b or not m:
                ok(False, f"{st}：看板与弹窗都出现", f"看板={bool(b)} 弹窗={bool(m)}")
                continue
            # 只比**状态流转**动词（开始处理 / 提交复验 / 复验通过 / 复验不通过）。
            #
            # 不参与比较的：
            #   - 「撤销」：审计操作，不是状态流转；
            #   - 「关闭」：关弹窗；
            #   - 「修改记录」「修改打回时间」：管理员专属的纠错入口，
            #     看板卡片上不摆（卡片放不下，纠错本来就在弹窗里做）。
            #     2026-12-24 角色改造后这个脚本用管理员登录，
            #     这两个按钮只在弹窗里出现，所以要把它们排除掉才能比。
            FLOW_VERBS = ("开始处理", "提交复验", "复验通过", "复验不通过")
            b_verbs = [a for a in b.get("acts", []) if a in FLOW_VERBS]
            m_verbs = [a for a in m.get("acts", []) if a in FLOW_VERBS]
            ok(
                sorted(b_verbs) == sorted(m_verbs),
                f"{st}：看板与弹窗动作动词一致",
                f"看板={b_verbs} 弹窗={m_verbs}",
            )

        print("\n=== 2. 终态说事实，不给死按钮 ===")
        for st, b in board_by_state.items():
            m = modals.get(st) or {}
            m_verbs = [a for a in m.get("acts", []) if a != "关闭"]
            if not m or m_verbs:
                continue  # 非终态
            ok(
                bool(b.get("note")) and b["note"] == m.get("note"),
                f"{st}：看板与弹窗的终态说明同一句",
                f"看板={b.get('note')!r} 弹窗={m.get('note')!r}",
            )
            ok("改状态…" not in b.get("acts", []), f"{st}：看板没有「改状态…」下拉", str(b.get("acts")))

        print("\n=== 3. 表格行内不做状态流转（动作进弹窗） ===")
        ok(len(table) >= 1, f"表格有行（{len(table)}）")
        bad = [t["acts"] for t in table if [a for a in t["acts"] if a != "撤销"]]
        ok(not bad, "表格行内除了「撤销」没有别的按钮", f"{bad[:3]}")

        br.close()

    print("\n" + "=" * 56)
    print(f"通过 {len(PASSES)} 项，失败 {len(FAILS)} 项")
    for f in FAILS:
        print(f"  - {f}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
