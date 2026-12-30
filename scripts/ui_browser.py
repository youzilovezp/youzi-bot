"""UI 回归的浏览器启动器。

**看门狗**：「起浏览器 / 开 context / 开页面 / 关浏览器」都套了 SIGALRM，超过
`PMTOOL_BROWSER_TIMEOUT`（默认 60s）就抛 `TimeoutError` 并写明原因。playwright 的
`new_context()` / `new_page()` 不受默认超时约束，连 `TimeoutError` 都不抛，脚本会
静默挂到被外部强杀 —— 看门狗把这种挂死变成响亮失败。实测闹钟打断卡死的 `new_page()`
之后进程能干净退出、不留孤儿浏览器。

**多进程是默认**（一个浏览器带多个 context，脚本原行为）。

2026-12-25 的历史：当时沙箱 profile（`~/.agents/agent-parity/agent_sandbox.py`）只发了
Chromium 的 `mach-register`、没发 `mach-lookup`，子进程取不到 rendezvous 端口：

    bootstrap_look_up org.chromium.Chromium.MachPortRendezvousServer.<pid>:
        Permission denied (1100)
    Network service crashed or was terminated, restarting service.

network service 无限重启 ⇒ renderer 起不来 ⇒ `new_page()` 永不返回（`launch()` 与
`new_context()` 都正常返回，所以看不出卡在哪一步；实测默认参数在沙箱里 5/5 全挂）。
当时的兜底是 `--single-process --no-zygote`（全部在浏览器进程内跑，不需要跨进程
rendezvous），代价是**一个浏览器只能带一个 context**：第二个 context 的 `new_page()`
直接 `TargetClosedError`，关掉唯一 context 之后这个浏览器也不能再开 context。

**根因已在沙箱侧修好**（agent-infra `50e0c3f`：register 与 lookup 成对放行，srt 与
seatbelt 两个后端都补了），沙箱里多进程恢复正常，所以这里默认不再降级。
`PMTOOL_CHROMIUM_MODE=single` 留给沙箱 profile 还没更新的机器 —— 那种环境下多进程会
挂，但看门狗会报出来，不会静默卡住。
"""

from __future__ import annotations

import os
import signal
import threading

#: 单进程模式的启动参数（`PMTOOL_CHROMIUM_MODE=single` 时用，见模块 docstring）。
SINGLE_PROCESS_ARGS = ["--single-process", "--no-zygote"]

#: 起浏览器 / 开 context / 开页面 / 关浏览器的上限，超过就抛 TimeoutError。
LAUNCH_TIMEOUT_S = float(os.environ.get("PMTOOL_BROWSER_TIMEOUT", "60"))


def _mode() -> str:
    """`multi`（默认，多进程）或 `single`（单进程兜底，一个 context 一个浏览器）。"""
    want = os.environ.get("PMTOOL_CHROMIUM_MODE", "").strip().lower()
    return want if want in ("single", "multi") else "multi"


def _engine() -> str:
    """要测的浏览器引擎：`chromium`（默认）/ `firefox` / `webkit`。

    用 `PMTOOL_BROWSER_ENGINE` 选。**只支持谷歌浏览器**（2026-12-30 用户定），
    所以默认就是 chromium；firefox / webkit 留着能跑，但不在支持范围内 ——
    留着是为了将来扩范围时不用重做，不是承诺它们通过。

    这里的 `chromium` 是 **playwright 自带的 chromium**，不是真正的 Google Chrome：
    两者同为 Blink，但真 Chrome 在 agent 沙箱里起不来
    （`~/Library/Application Support/Google/Chrome` 不在放行范围内，
    报「Failed to create a ProcessSingleton for your profile directory」）。
    """
    want = os.environ.get("PMTOOL_BROWSER_ENGINE", "").strip().lower()
    return want if want in ("chromium", "firefox", "webkit") else "chromium"


class _Deadline:
    """SIGALRM 看门狗：把「静默挂死」变成响亮的 TimeoutError。

    只在主线程装（signal 的限制）；非主线程调用时什么也不做。
    """

    def __init__(self, what: str) -> None:
        self._what = what
        self._armed = False
        self._prev = None

    def _fire(self, signum, frame):
        raise TimeoutError(
            f"{self._what} 超过 {LAUNCH_TIMEOUT_S:.0f}s 没返回。"
            + (
                "本机历史症状：沙箱 profile 只放 mach-register 没放 mach-lookup，"
                "多进程 Chromium 的 network service 无限重启、renderer 起不来"
                "（agent-infra 50e0c3f 已修，本机 profile 需 agent-stack install "
                "或手动同步才生效）。若在还没更新 profile 的机器上跑，"
                "用 PMTOOL_CHROMIUM_MODE=single 走单进程兜底。"
                if "chromium" in self._what
                else
                "注意：Firefox / WebKit 在 agent 沙箱里起不来 —— 它们启动时要写"
                "自己的安装目录（Firefox 的 sandbox extension issue file、"
                "WebKit 的 profile 目录），沙箱只放行 workspace，"
                "于是报「Could not find profile folder」或超时。"
                "这两个引擎必须在沙箱外跑（用 eval / computer 的 host 环境），"
                "别把这个当成产品问题。"
            )
        )

    def __enter__(self):
        if threading.current_thread() is threading.main_thread():
            self._prev = signal.signal(signal.SIGALRM, self._fire)
            signal.setitimer(signal.ITIMER_REAL, LAUNCH_TIMEOUT_S)
            self._armed = True
        return self

    def __exit__(self, *exc_info):
        if self._armed:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, self._prev)
        return False


class _Context:
    """真实 BrowserContext 的薄代理。

    只做两件事：给 `new_page()` 套上超时（卡死就发生在这一步），以及把 `.browser`
    指回逻辑浏览器 —— 脚本里 `ctx.browser.new_context()` 在单进程模式下必须换一个新
    真浏览器，原来的那个已经带不动第二个 context。其它属性（`add_init_script` /
    `cookies` / `clear_cookies` / `on` …）原样转发给真实对象。
    """

    def __init__(self, real, owner, browser) -> None:
        self._real = real
        self._owner = owner
        self._browser = browser

    def new_page(self, **kwargs):
        with _Deadline("开页面"):
            return self._real.new_page(**kwargs)

    @property
    def browser(self):
        return self._owner

    def close(self) -> None:
        with _Deadline("关 context"):
            self._real.close()

    def __getattr__(self, name):
        return getattr(self._real, name)


class Browser:
    """脚本眼里「一个浏览器」；单进程模式下内部可能有好几个真浏览器（一个 context 一个）。

    只实现脚本真正用到的三个方法：`new_context()` / `new_page()` / `close()`。
    返回的 context 是 `_Context` 代理、page 是 playwright 的真对象，所以
    `page.context.cookies()`、`ctx.add_init_script()`、`ctx.clear_cookies()` 照旧能用。
    """

    def __init__(self, pw) -> None:
        self._pw = pw
        self._mode = _mode()
        self._engine = _engine()
        self._spawned: list = []  # 起过的所有真浏览器
        self._idle: list = []  # context 已关、可以回收的真浏览器
        self._shared = None  # multi 模式下复用的那个

    # -- 内部 ---------------------------------------------------------------
    def _spawn(self):
        kwargs: dict = {"headless": True}
        # 单进程兜底是 Chromium 专属（--single-process / --no-zygote）。
        # Firefox 与 WebKit 没有对应开关，传了会直接起不来 ——
        # 那两个引擎在 agent 沙箱里本来就起不来（要写自己的安装目录），
        # 单进程模式对它们没有意义。
        if self._mode == "single" and self._engine == "chromium":
            kwargs["args"] = list(SINGLE_PROCESS_ARGS)
        with _Deadline(f"起浏览器（{self._engine}）"):
            browser = getattr(self._pw, self._engine).launch(**kwargs)
        self._spawned.append(browser)
        return browser

    def _reap(self) -> None:
        while self._idle:
            browser = self._idle.pop()
            try:
                with _Deadline("回收浏览器"):
                    browser.close()
            except Exception:
                pass  # 已经跟着 context 一起没了 / 关不掉也不影响后续

    def _browser_for_next(self):
        self._reap()
        if self._mode == "multi":
            # 多进程模式：复用同一个浏览器（context 关光之后它可能已经不在了，那就再起一个）
            if self._shared is None or not self._shared.is_connected():
                self._shared = self._spawn()
            return self._shared
        return self._spawn()

    def _mark_idle_on_close(self, real, browser) -> None:
        """单进程模式下 context 关掉后，它的浏览器不能再开新东西，记下来等回收。

        回调里只往列表里塞，不调 playwright 的同步 API（事件回调里再进同步 API 有重入风险）。
        """
        if self._mode == "single":
            real.on("close", lambda _target, b=browser: self._idle.append(b))

    # -- 脚本用到的三个方法 -------------------------------------------------
    def new_context(self, **kwargs) -> _Context:
        browser = self._browser_for_next()
        with _Deadline("开 context"):
            real = browser.new_context(**kwargs)
        self._mark_idle_on_close(real, browser)
        return _Context(real, self, browser)

    def new_page(self, **kwargs):
        """`browser.new_page()` 风格（隐式 context）。单进程模式下同样独占一个真浏览器。"""
        browser = self._browser_for_next()
        with _Deadline("开页面"):
            return browser.new_page(**kwargs)

    def close(self) -> None:
        for browser in self._spawned:
            try:
                with _Deadline("关浏览器"):
                    browser.close()
            except Exception:
                pass
        self._spawned.clear()
        self._idle.clear()
        self._shared = None


def launch_browser(pw) -> Browser:
    """起一个「逻辑浏览器」。UI 回归脚本都用它，不要再直接 `pw.chromium.launch()`。

    默认多进程（一个浏览器带多个 context）；`PMTOOL_CHROMIUM_MODE=single` 时降级为
    单进程 + 一个 context 一个浏览器（给沙箱 profile 还没更新的机器兜底）。
    """
    return Browser(pw)
