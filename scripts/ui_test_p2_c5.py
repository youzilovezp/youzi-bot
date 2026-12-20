"""C5 回归：看板卡片跨列移动的空间连续性 + 命令失败就地说明原因。

锁的是两件用户能直接感觉到的事：

1. **空间连续性** —— 卡片落位不是硬切。松手那一帧 x 从 366 跳到 532，
   中间没有过渡帧，用户看到的是「卡片瞬移」。FLIP 补间之后，
   落位期间卡片上应该有位移补间。

2. **失败就地说明** —— 命令失败时，原因落在出错那张卡上（role=alert），
   不是只在屏幕顶部居中的 toast。toast 离第四列的卡片 356px，
   用户在看第一列时提示在视野外，只看到卡片跳回去却不知道为什么。

两个实现陷阱（写测试时踩过，记在这里省得再踩）：

- **不能按「第一列」取卡**：种子里「待处理」只有一张卡，第一段拖走之后
  第二段 `.board .col .card` 抓到的「第一张」其实在「处理中」列，
  往同列拖 `to === from`，压根不发命令 —— 于是「失败路径」根本没被触发。
  必须用明确的列选择器 `[data-col="…"] .card`。

- **不能瞬时采样动画**：补间只有 150ms，轮询容易错过。
  改成把 `Element.prototype.animate` 包一层计数器，
  拖完之后看「卡片上被调过几次 animate」。
"""

import os
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from ui_testkit import UI, as_user  # noqa: E402

RESULTS = []


def ok(cond, msg):
    RESULTS.append((bool(cond), msg))
    print(("  ✅ " if cond else "  ❌ ") + msg)


def install_animate_counter(page):
    """把 Element.prototype.animate 包一层，数卡片身上被调过几次 animate。"""
    page.evaluate(
        """() => {
          window.__cardAnims = 0
          if (Element.prototype.__origAnimate) return
          const orig = Element.prototype.animate
          Element.prototype.__origAnimate = orig
          Element.prototype.animate = function (...args) {
            if (this.classList && this.classList.contains('card')) {
              window.__cardAnims += 1
            }
            return orig.apply(this, args)
          }
        }"""
    )


def card_anim_count(page):
    return page.evaluate("() => window.__cardAnims || 0")


def drag_card(page, src_col, dst_col):
    """把 src_col 列的第一张卡拖到 dst_col 列，返回被拖卡片的 data-fid。

    列选择器是显式的：种子里「待处理」只有一张卡，拖走之后就空了，
    不能用 `.board .col .card` 的「第一个」当来源。
    """
    src = page.locator(f'[data-col="{src_col}"] .card').first
    if page.locator(f'[data-col="{src_col}"] .card').count() == 0:
        return None
    fid = src.get_attribute("data-fid")
    a = src.bounding_box()
    b = page.locator(f'[data-col="{dst_col}"]').bounding_box()
    if not a or not b:
        return None
    sy = a["y"] + min(20, a["height"] / 2)
    page.mouse.move(a["x"] + a["width"] / 2, sy)
    page.mouse.down()
    for i in range(1, 25):
        page.mouse.move(
            a["x"] + a["width"] / 2
            + (b["x"] + b["width"] / 2 - a["x"] - a["width"] / 2) * i / 24,
            sy,
        )
        page.wait_for_timeout(20)
    page.mouse.up()
    return fid


def open_board(page):
    as_user(page, "admin")
    page.goto(f"{UI}/follow-ups?view=board", wait_until="networkidle")
    page.wait_for_selector(".board .card", timeout=15000)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ---- 1. 落位有补间 ----
        # 源列用「待处理」（种子 1 张），目标列用「处理中」。
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        open_board(page)
        install_animate_counter(page)

        fid = drag_card(page, "待处理", "处理中")
        ok(bool(fid), f"第一列有卡可拖（{fid[:8] if fid else '无'}）")
        if fid:
            page.wait_for_timeout(1200)
            n = card_anim_count(page)
            ok(n > 0, f"落位期间卡片上有位移补间（animate 调用 {n} 次）")
            col = page.evaluate(
                """(fid)=>document.querySelector(`.card[data-fid='${fid}']`)?.closest('.col')?.dataset?.col || ''""",
                fid,
            )
            ok(col == "处理中", f"拖动后卡片落在目标列（实测 {col!r}）")
        page.close()

        # ---- 2. 命令失败时错误落在卡上 ----
        # 这时「待处理」已空（第一段把唯一一张拖走了），所以源列改用
        # 「处理中」（现在两张）、目标列「待确认」—— 合法转移「提交复验」。
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        open_board(page)

        hit = []

        def _fail(route):
            hit.append(route.request.url)
            route.fulfill(
                status=500,
                content_type="application/json",
                body='{"detail":"测试用的失败"}',
            )

        page.route("**/api/commands/**", _fail)

        fid2 = drag_card(page, "处理中", "待确认")
        ok(bool(fid2), f"第二段有卡可拖（{fid2[:8] if fid2 else '无'}）")
        page.wait_for_timeout(1200)

        if fid2:
            ok(len(hit) >= 1, f"状态命令被拦住（route 命中 {len(hit)} 次）")

            err = page.locator(f".card[data-fid='{fid2}'] [role='alert']")
            ok(
                err.count() > 0 and err.first.is_visible(),
                "命令失败时错误就地显示在出错卡片上",
            )
            text = err.first.inner_text().strip() if err.count() else ""
            ok(bool(text), f"错误有文案（{text[:40]!r}）")

            col = page.evaluate(
                """(fid)=>document.querySelector(`.card[data-fid='${fid}']`)?.closest('.col')?.dataset?.col || ''""",
                fid2,
            )
            ok(col == "处理中", f"命令失败时卡片回到原列（实测 {col!r}）")

            dup = page.evaluate(
                """(fid)=>document.querySelectorAll(`.card[data-fid='${fid}']`).length""",
                fid2,
            )
            ok(dup == 1, f"命令失败时没有重复卡片（实测 {dup} 份）")
        page.close()

        browser.close()

    print()
    failed = [m for good, m in RESULTS if not good]
    print(f"通过 {len(RESULTS) - len(failed)} 项，失败 {len(failed)} 项")
    for m in failed:
        print("  - " + m)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
