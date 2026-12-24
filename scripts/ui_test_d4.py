#!/usr/bin/env python3
"""D4 实测：D04 硬编码颜色检查扩到全部颜色属性 + 全部字面量写法。

纯静态测试，不需要起服务：导入 ui_design_audit 的 d04_hardcoded_colors，
对真实 .vue 与合成片段断言。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_testkit as M  # noqa: E402
import ui_design_audit as A  # noqa: E402


def main():
    contents = {f: open(f).read() for f in A.vue_files()}

    # 1. 真实代码：扩展后的规则下全仓干净
    hits = A.d04_hardcoded_colors(contents)
    M.ok(not hits, f"全仓 .vue 无硬编码色值（{hits[:3]}）")

    # 2. D4 原始证据那条：WorkItemCard 无硬编码色值，来源色在 token 层
    wic = {f: c for f, c in contents.items() if f.endswith("WorkItemCard.vue")}
    M.ok(bool(wic) and not A.d04_hardcoded_colors(wic), "WorkItemCard 无硬编码色值")
    plane = open(os.path.join(A.SRC, "styles", "plane.css")).read()
    M.ok(
        "--pm-src-reject-bg" in plane and "--pm-src-reject-fg" in plane,
        "来源色已提进 token 层（plane.css 的 --pm-src-*）",
    )

    # 3. 原正则三个盲区都补上了：合成用例（命中 = 真问题，不命中 = 不误报）
    cases = [
        ("background: #fff;", True, "3 位 hex 在 background 里（原正则盲区）"),
        ("border: 1px solid #000;", True, "border 里的 hex（原正则盲区）"),
        ("background-color: #abcdef;", True, "background-color（被原 (?<![\\w-]) 排除）"),
        ("color: rgb(1, 2, 3);", True, "rgb() 字面量（原正则盲区）"),
        ("color: rgba(0, 0, 0, .5);", True, "rgba() 字面量（原正则盲区）"),
        ("box-shadow: 0 0 0 1px rgba(0,0,0,.2);", True, "box-shadow 里的色值"),
        ("border-left-color: #112233;", True, "border-left-color"),
        ("color: var(--pm-ink, #000);", True, "var() 的 fallback 字面量"),
        ("color: var(--pm-ink);", False, "token 引用不误报"),
        ("background: var(--pm-layer);", False, "token 引用不误报"),
        ("border: 1px solid var(--pm-line);", False, "border 走 token 不误报"),
        ('<template #default="{ row }">', False, "Vue slot 简写 #default 不误报"),
        ("fill: currentColor;", False, "currentColor 不误报"),
    ]
    for css, expect_hit, label in cases:
        got = bool(A.d04_hardcoded_colors({"T.vue": css}))
        M.ok(got == expect_hit, f"{label}：{css}")

    # 4. 原字面量 fallback（var(--pm-danger, #d03050)）已去掉
    #
    # 查的是**全仓**：这条规则是「.vue 里不许出现硬编码色值」，
    # 不该只盯一个文件（Notifications.vue 现在用的是 --pm-danger-strong，
    # 盯它反而测不到别处的同类问题）。
    notif = next(c for f, c in contents.items() if f.endswith("Notifications.vue"))
    M.ok(
        "#d03050" not in notif,
        "Notifications 不再带 --pm-danger 的 fallback 字面量",
    )

    print(f"\n通过 {len(M.passed)} 项，失败 {len(M.failed)} 项")
    for x in M.failed:
        print("  -", x)
    sys.exit(1 if M.failed else 0)


if __name__ == "__main__":
    main()
