"""C7：表格 / 看板 / 弹窗三处的动作语义一致。

锁三件事：
  1. 同一个状态下，看板、表格、弹窗三处给出的**动作集合**一致
  2. 终态不给死按钮：看板、表格都改说事实，且与弹窗同一句文案
  3. 三处都直出全部合法动作，不再保留重复的「改状态…」下拉

为什么要有这条：三处各写各的动作时，语义必然漂移。
2026-12 改版：每个状态最多 1–2 个合法目标，直出按钮已覆盖全部转移，
重复的下拉只会让同一决策出现两套词表。
"""

import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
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
  for (const c of document.querySelectorAll('[data-col]')) {
    const state = c.getAttribute('data-col')
    const card = c.querySelector('.wi-card')
    if (!card) continue
    const acts = [...card.querySelectorAll('.wi-actions button')]
      .map(b => b.textContent.trim()).filter(Boolean)
    const note = card.querySelector('.action-terminal')?.textContent.trim() || ''
    out.push({ state, acts, note })
  }
  return out
}
"""

TABLE_JS = """
() => {
  const h = [...document.querySelectorAll('.vxe-header--column')]
  const sc = h.find(x => x.textContent.includes('状态'))?.getAttribute('colid')
  const out = []
  for (const r of document.querySelectorAll('.vxe-body--row')) {
    const st = r.querySelector(`td[colid="${sc}"]`)
    // 2026-12-20 改版后状态列是自定义模板（.status-pill 药丸），不再有 .vxe-cell--label
    const status =
      st?.querySelector('.status-pill')?.textContent.trim() ||
      st?.querySelector('.vxe-cell')?.textContent.trim() ||
      '?'
    const acts = [...r.querySelectorAll('.action-cell button')]
      .map(b => b.textContent.trim()).filter(Boolean)
    const note = r.querySelector('.action-terminal')?.textContent.trim() || ''
    out.push({ status, acts, note })
  }
  return out
}
"""

MODAL_JS = """
() => {
  const foot = document.querySelector('.fu-foot')
  if (!foot) return null
  return {
    note: foot.querySelector('.fu-muted')?.textContent.trim() || '',
    acts: [...foot.querySelectorAll('button')].map(b => b.textContent.trim()).filter(Boolean),
  }
}
"""


def main():
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1440, "height": 900})
        as_user(pg, "lead", "/follow-ups?view=board")
        pg.wait_for_selector(".wi-card", timeout=15000)
        board = pg.evaluate(BOARD_JS)

        pg.goto(f"{UI}/follow-ups?view=table")
        pg.wait_for_selector(".vxe-body--row", timeout=15000)
        table = pg.evaluate(TABLE_JS)

        # 逐个状态打开详情弹窗
        modals = {}
        seen = set()
        for idx, row in enumerate(table):
            st = row["status"]
            if st in seen:
                continue
            seen.add(st)
            pg.evaluate(
                '(i) => { const row = document.querySelectorAll(".vxe-body--row")[i];'
                ' const cell = row?.querySelector(".status-pill") || row?.querySelector(".vxe-cell");'
                ' cell?.click(); }',
                idx,
            )
            pg.wait_for_selector(".fu-foot", timeout=8000)
            pg.wait_for_timeout(250)
            modals[st] = pg.evaluate(MODAL_JS)
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(250)

        board_by_state = {b["state"]: b for b in board}
        table_by_state = {t["status"]: t for t in table}

        print("\n=== 1. 三处动作集合一致 ===")
        for st in sorted(set(board_by_state) | set(table_by_state) | set(modals)):
            b = board_by_state.get(st, {})
            t = table_by_state.get(st, {})
            m = modals.get(st, {})
            if not b or not t or not m:
                ok(False, f"{st}：三处都出现", f"看板={bool(b)} 表格={bool(t)} 弹窗={bool(m)}")
                continue
            # 「撤销」是审计操作，不是状态流转，不参与语义比较。
            terminal = m["acts"] == ["关闭"] or not m["acts"]
            if terminal:
                # 终态没有**状态流转**动作，但「撤销」是审计操作，终态仍可能有
                # （工单刚被关闭，用户要能撤回这一步）。所以只排除流转类动作。
                b_flow = [a for a in b["acts"] if a not in ("撤销",)]
                t_flow = [a for a in t["acts"] if a not in ("撤销",)]
                same = not b_flow and not t_flow
                ok(
                    same,
                    f"{st}：终态三处都没有状态流转动作",
                    f"看板={b['acts']} 表格={t['acts']}",
                )
            else:
                t_verbs = [a for a in t["acts"] if a not in ("撤销",)]
                b_verbs = [a for a in b["acts"] if a not in ("撤销",)]
                m_verbs = [a for a in m["acts"] if a not in ("关闭",)]
                ok(
                    sorted(t_verbs) == sorted(m_verbs),
                    f"{st}：表格与弹窗动作动词一致",
                    f"表格={t_verbs} 弹窗={m_verbs}",
                )
                ok(
                    sorted(b_verbs) == sorted(m_verbs),
                    f"{st}：看板与弹窗动作动词一致",
                    f"看板={b_verbs} 弹窗={m_verbs}",
                )

        print("\n=== 2. 终态说事实，不给死按钮 ===")
        for st, b in board_by_state.items():
            m = modals.get(st, {})
            if not m or (m["acts"] and m["acts"] != ["关闭"]):
                continue  # 非终态
            ok("改状态…" not in b["acts"], f"{st}：看板没有 disabled 的「改状态…」", str(b["acts"]))
            ok(
                bool(b["note"]) and b["note"] == m["note"],
                f"{st}：看板与弹窗的终态说明同一句",
                f"看板={b['note']!r} 弹窗={m['note']!r}",
            )
        for st, t in table_by_state.items():
            m = modals.get(st, {})
            if not m or (m["acts"] and m["acts"] != ["关闭"]):
                continue  # 非终态
            ok("改状态…" not in t["acts"], f"{st}：表格没有 disabled 的「改状态…」", str(t["acts"]))
            ok(
                bool(t["note"]) and t["note"] == m["note"],
                f"{st}：表格与弹窗的终态说明同一句",
                f"表格={t['note']!r} 弹窗={m['note']!r}",
            )

        print("\n=== 3. 不再保留重复的「改状态…」下拉 ===")
        for st in sorted(set(board_by_state) | set(table_by_state) | set(modals)):
            b = board_by_state.get(st, {})
            t = table_by_state.get(st, {})
            m = modals.get(st, {})
            if not m or m["acts"] == ["关闭"] or not m["acts"]:
                continue  # 终态没有下拉
            ok(
                "改状态…" not in b["acts"] and "改状态…" not in t["acts"],
                f"{st}：看板与表格都不再有重复的「改状态…」下拉",
                f"看板={b['acts']} 表格={t['acts']}",
            )

        br.close()

    print("\n" + "=" * 56)
    print(f"通过 {len(PASSES)} 项，失败 {len(FAILS)} 项")
    for f in FAILS:
        print(f"  - {f}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
