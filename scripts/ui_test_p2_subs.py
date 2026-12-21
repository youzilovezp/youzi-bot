"""通知订阅串行化的回归。

锁三件事：
  1. 同一事件类型连点多次，请求按**发起顺序**到达服务端（串行化）
  2. 界面显示的状态与服务端一致（不出现「以为订阅了但没订阅」）
  3. 不同事件类型互不阻塞（串行化是按 key 的，不是全局一条队）

第 1 条是核心：后端是 upsert，**后到的赢**。
旧实现各发各的，请求到达顺序不保证 —— 实测连点两次时
POST 的发出顺序是 subscribed:false → subscribed:true（与点击顺序相反）。
"""

import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ui_testkit import expand_password_form  # noqa: E402

UI = os.environ.get("PMTOOL_UI", "http://127.0.0.1:5173")

FAILS = []
PASSES = []


def ok(cond, name, detail=""):
    (PASSES if cond else FAILS).append(name)
    mark = "✅" if cond else "❌"
    print(f"  {mark} {name}" + (f"（{detail}）" if detail else ""), flush=True)


def main():
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1440, "height": 900})
        pg.goto(f"{UI}/login")
        pg.wait_for_timeout(1200)
        expand_password_form(pg)
        pg.fill("#login-username", "admin")
        pg.fill("#login-password", "admin")
        pg.click("#login-password-submit")
        pg.wait_for_timeout(2500)

        pg.goto(f"{UI}/notifications", wait_until="networkidle")
        pg.wait_for_timeout(2500)

        # 记录 POST 的发出顺序，并统计「同时在飞」的请求数。
        #
        # 关键：要在**请求真的重叠**时测，才测得出串行化。
        # 本地接口 80ms，点间隔 40ms —— 前一个响应早回来了，顺序问题不出现。
        # 所以在 fetch 里人为加 250ms 延迟，让请求叠在一起。
        #
        # 延迟放在**浏览器里**而不是 Playwright 的 route handler：
        # sync API 的 handler 一 sleep 就阻塞整个事件循环；
        # 写成 async def 则是「coroutine was never awaited」，协程根本没执行
        # （表现为请求没被拦住、计数只有 1 而不是 3）。
        pg.evaluate(
            """()=>{
              window.__posts=[];
              window.__maxInFlight=0;
              window.__inFlight=0;
              const of=window.fetch;
              window.fetch=async(...a)=>{
                const url=typeof a[0]==='string'?a[0]:(a[0]?.url||'');
                const method=(a[1]?.method||'GET').toUpperCase();
                const isSub = url.includes('/api/notification/subscriptions') && method==='POST';
                if(!isSub) return of(...a);
                await new Promise(r=>setTimeout(r,250));
                window.__inFlight++;
                window.__maxInFlight=Math.max(window.__maxInFlight, window.__inFlight);
                window.__posts.push({t:Math.round(performance.now()),
                                     body:String(a[1]?.body||'')});
                try{
                  return await of(...a);
                } finally {
                  window.__inFlight--;
                }
              };
            }"""
        )

        # ---- 1. 连点三次同一事件类型：请求必须按点击顺序发出 ----
        # 订阅控件现在是**三态按钮组**（只发给我 / 按角色发 / 不发给我），
        # 不再是三态复选框。连点「只发给我」与「不发给我」交替，
        # 验证的仍然是「同一 event_type 的请求按发起顺序到达服务端」。
        row = pg.locator(".sub-row").first
        only_me = row.locator(".sub-choice-btn", has_text="只发给我").first
        not_me = row.locator(".sub-choice-btn", has_text="不发给我").first
        ok(only_me.count() >= 1 and not_me.count() >= 1, "订阅选项按钮存在")

        # 交替点三次：订阅 → 退订 → 订阅
        for b in (only_me, not_me, only_me):
            b.click()
            pg.wait_for_timeout(40)
        pg.wait_for_timeout(2500)

        posts = pg.evaluate("()=>window.__posts || []")
        ok(len(posts) == 3, f"发了 3 个请求（实测 {len(posts)}）")

        # 串行化的直接判据：同一事件类型**同时最多一个请求在飞**。
        # 旧实现是各发各的，250ms 的延迟里三个都叠着（maxInFlight=3）。
        max_in_flight = pg.evaluate("()=>window.__maxInFlight")
        ok(
            max_in_flight == 1,
            "同一事件类型同时最多一个请求在飞（串行）",
            f"实测 maxInFlight={max_in_flight}",
        )

        # 解析 body 里的 subscribed 值
        seq = []
        for p in posts:
            try:
                body = json.loads(p["body"])
                seq.append((p["t"], body["items"][0]["subscribed"]))
            except Exception:
                pass
        ok(len(seq) == 3, f"三个请求体都能解析（实测 {len(seq)}）")
        if len(seq) == 3:
            ok(
                seq[0][1] is True and seq[1][1] is False and seq[2][1] is True,
                "请求按点击顺序发出（订阅→退订→订阅）",
                f"实测顺序 {[s[1] for s in seq]}",
            )
            # 时间戳必须递增 —— 串行化意味着后一个请求在前一个完成后才发
            ok(
                seq[0][0] < seq[1][0] < seq[2][0],
                "请求的发出时刻严格递增（串行，不重叠）",
                f"{[s[0] for s in seq]}",
            )

        # ---- 2. 界面与服务端一致 ----
        #
        # 这条锁的是一个更隐蔽的 bug：api/index.js 的 post() 按
        # 「method + path + body」做在途去重。旧实现里第 1 次点击（订阅）
        # 和第 3 次点击（订阅）body 完全相同 —— 第 3 次被第 1 次的
        # 在途 Promise 吞掉，服务端只收到两个请求。
        # 结果：界面显示「已订阅」，服务端实际是「已退订」→ 通知静默丢失。
        # 串行化后第 3 个请求要等前两个落地，在途窗口已过，不会被吞。
        ui_state = pg.evaluate(
            """()=>{
              const row=document.querySelector('.sub-row');
              const on=row.querySelector('.sub-choice-btn--on');
              return {tag: on?on.innerText.trim():null};
            }"""
        )
        srv = pg.evaluate(
            """async()=>{
              const r=await fetch('/api/notification/subscriptions');
              const j=await r.json();
              return j.find(x=>x.event_type==='round.submitted').state;
            }"""
        )
        srv_tag = {"subscribed": "只发给我", "unsubscribed": "不发给我"}.get(srv, None)
        ok(
            srv_tag is not None and ui_state["tag"] == srv_tag,
            "界面显示与服务端一致",
            f"界面「{ui_state['tag']}」vs 服务端 {srv!r}",
        )

        # ---- 3. 不同事件类型互不阻塞 ----
        pg.evaluate("()=>window.__posts=[]")
        rows = pg.locator(".sub-row")
        for i in range(3):
            rows.nth(i).locator(".sub-choice-btn", has_text="只发给我").first.click()
            pg.wait_for_timeout(30)
        pg.wait_for_timeout(2500)
        posts2 = pg.evaluate("()=>window.__posts || []")
        types = []
        for p in posts2:
            try:
                body = json.loads(p["body"])
                types.append((p["t"], body["items"][0]["event_type"]))
            except Exception:
                pass
        ok(len(types) == 3, f"三个不同事件类型都发了请求（实测 {len(types)}）")
        if len(types) == 3:
            # 串行化是按 key 的：三个不同 key 的请求应该几乎同时发出（时间戳接近）
            spread = max(t for t, _ in types) - min(t for t, _ in types)
            ok(
                spread < 1500,
                "不同事件类型互不阻塞（三个请求在 1.5 秒内都发出去了）",
                f"时间跨度 {spread}ms",
            )

        br.close()

    print(f"\n通过 {len(PASSES)} 项，失败 {len(FAILS)} 项", flush=True)
    if FAILS:
        print("失败：", FAILS, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
