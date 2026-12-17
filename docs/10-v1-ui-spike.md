# V1 验证报告：UI 叠层兼容 spike

> 验证日期 2026-12-17。任务：vxe-table × naive-ui × vue-draggable-plus 同页，
> 验证 z-index 叠层无遮挡（vxe-table issue #3297 风险）。
> **结论：三层叠放兼容，可用。但过程中发现 3 个会直接卡住 T3 的坑，其中 1 个是选型错误。**

---

## 0. 结论速览

| 验证项 | 结果 |
|---|---|
| 表格 + 弹窗 + 拖拽看板同页 | ✅ 通过 |
| 弹窗盖住表格与看板 | ✅ 通过（z-index 2000 > 固定条 1000，命中测试确认） |
| 拖拽改状态 | ✅ 通过（卡片 [1,1,1] → [0,2,1]，事件正常触发） |
| 表格 tooltip 被固定条遮挡 | ✅ 无遮挡（用 `show-overflow="title"` 模式） |

**但发现 3 个坑，其中 1 个推翻了选型：**

| # | 坑 | 严重度 | 处置 |
|---|---|---|---|
| P1 | **`vxe-table` 版本号在 npm 上不存在** | 🔴 阻塞 | 4.24.17 → **4.24.16** |
| P2 | **`vxe-table` 依赖声明为空，缺 `@vxe-ui/core`** | 🔴 阻塞 | 必须显式安装 |
| P3 | **接入 `VxeTooltip` 导致页面死循环挂死** | 🔴 阻塞 | 改用 `show-overflow="title"`，不装 tooltip 组件 |

---

## 1. P1：版本号错误（会直接导致 `npm install` 失败）

上一轮我按 GitHub tag 锁了 `vxe-table@4.24.17`。**实测 npm 上不存在这个版本**：

```
$ curl https://registry.npmmirror.com/vxe-table/4.24.17  →  http=404
$ npm view vxe-table version                            →  4.24.16
```

npm 最新是 **4.24.16**（发布 2026-12-14）。GitHub 有 4.24.17 的 tag，但**没发到 npm**。

**教训**：GitHub tag ≠ npm 发布版本。锁版本必须以 registry 为准。

**修正**：`vxe-table@4.24.16`（不是 4.24.17）。

---

## 2. P2：依赖声明缺失（装了就报错）

`vxe-table@4.24.16` 的 package.json：

```json
{ "dependencies": undefined, "peerDependencies": undefined }
```

**两个字段都是空的**，但它的 `es/components.js` 第一行就是：

```js
import { VxeUI } from "@vxe-ui/core";
```

**结果**：`npm install vxe-table` 之后构建直接失败：

```
Error: Rolldown failed to resolve import "@vxe-ui/core"
  from ".../node_modules/vxe-table/es/components.js"
```

**修正**：必须显式安装 `@vxe-ui/core`（实测装到 4.5.18）。

> 这是包的依赖声明缺陷，不是我们的用法问题。**任何用 vxe-table 的项目都会踩**。

---

## 3. P3：接入 VxeTooltip 导致页面挂死（最严重的发现）

### 3.1 现象

表格的 `show-overflow`（单元格溢出省略 + tooltip）需要 `VxeTooltip` 组件。
而 **`vxe-tooltip` 这个包在 npm 上不存在**（404）。它实际来自 `vxe-pc-ui/es/tooltip`。

装上 `vxe-pc-ui` 并注册 `VxeTooltip` 后，**页面彻底挂死**：

```
timedOut: true
result: { hang: true }
errs: [
  "TypeError: Cannot read properties of undefined (reading 'icon')",
  "[vxe table v4.24.16] [table] column.field=\"id\" 重复了，这可能会导致某些功能无法使用",
  "[vxe table v4.24.16] [table] column.field=\"title\" 重复了，...",
  ... （列重复警告无限刷屏）
]
```

**实际影响**：两个 Chrome 渲染进程 CPU 飙到 120%，浏览器 tab 无响应，
连 Playwright 的 `browser_close` 都超时。**这不是"有点卡"，是页面死循环。**

### 3.2 根因

`vxe-table` 与 `vxe-pc-ui` 是两个包，各自注册组件。**同时 `app.use()` 两者会重复注册列组件**，
触发 vxe-table 的「column.field 重复」警告并进入无限重渲染，
最终在读取某个未定义配置的 `.icon` 时抛错。

### 3.3 绕过方案（已验证有效）

**不注册 `VxeTooltip`，改用 `show-overflow="title"`**：

```html
<!-- 会挂死 -->
<vxe-table border show-overflow :data="rows">

<!-- 正常 -->
<vxe-table border show-overflow="title" :data="rows">
```

`title` 模式用浏览器原生 title 属性做提示，不需要 tooltip 组件。

**验证结果**：`timedOut: false`，表格 15 个单元格正常渲染，**0 个 console error**。

### 3.4 对方案的影响

- **不要引入 `vxe-pc-ui`**（至少不要与 vxe-table 同时 `app.use()`）。
- 单元格溢出提示用 `title` 模式。若后续确实需要富文本 tooltip，
  再单独评估（可能需要自己写浮层，不依赖 vxe-tooltip）。
- **T3 增加一条验收**：表格 tooltip 模式必须用 `title`，且不得注册 `VxeTooltip`。

---

## 4. 叠层验证结果（V1 的核心目标）

实测环境：Chrome（系统版），视口 1100×900，底部有 `z-index: 1000` 的固定条。

### 4.1 表格
```json
{ "w": 1068, "h": 180, "cells": 15 }
```
正常渲染，3 行 × 5 列。

### 4.2 弹窗叠层
```json
{
  "card": { "w": 520, "h": 222, "top": 339, "bottom": 561 },
  "fixedTop": 857,
  "fixedZ": "1000",
  "topElementIsCard": true,
  "topElementClass": "n-input__input-el"
}
```

**关键判定**：`document.elementFromPoint()` 在弹窗中心返回的是**弹窗内的 input 元素**
（`topElementIsCard: true`），说明弹窗在所有下层元素之上，没有被遮挡。

naive-ui 弹窗 z-index = 2000 > 固定条 1000。截图视觉确认：
表格、看板、弹窗三层叠放正确，弹窗盖住表格与看板，固定条未被遮挡。

### 4.3 拖拽
```json
{ "before": [1,1,1], "after": { "cols": [0,2,1], "log": "拖拽完成 0 -> 1（改状态必须走状态机命令）" } }
```

卡片从「待处理」成功移到「处理中」，`@end` 事件正常触发。

> 注：`dragTo()` 无效，必须用真实鼠标事件序列（`mouse.move` → `down` → `move` → `up`）。
> 这是 vue-draggable-plus 对合成事件的要求，不是缺陷。

### 4.4 表格 tooltip 与固定条

`show-overflow="title"` 用浏览器原生 title，**不存在被 z-index 遮挡的问题**
（原生 title 由浏览器渲染在所有内容之上）。

**vxe-table issue #3297 的风险因此规避** —— 该 issue 针对的是它自己的 tooltip 浮层，
我们不用那个浮层。

---

## 5. 一个额外发现：naive-ui 组件必须显式 import

初次运行时弹窗和 tag 完全不渲染，且**无报错**。原因是 `<script setup>` 里漏了 import：

```js
import { NConfigProvider, NMessageProvider, NButton, NModal, NCard, NSpace, NTag, NInput } from 'naive-ui'
import { VueDraggable } from 'vue-draggable-plus'
```

naive-ui 不是全局注册（不像 vxe-table 有 `app.use()`），**漏 import 会静默不渲染**。
这是 Vue 3 + 按需引入的常见坑，T3 实现时注意。

---

## 6. 修正后的前端依赖清单

| 包 | 版本 | 备注 |
|---|---|---|
| `vue` | 3.5.47 | 实测可用 |
| `naive-ui` | 2.45.3 | **必须按需 import**，无全局注册 |
| `vxe-table` | **4.24.16** | ⚠️ 不是 4.24.17（npm 无此版本） |
| `@vxe-ui/core` | **4.5.18** | ⚠️ **必须显式安装**（vxe-table 未声明依赖） |
| `vue-draggable-plus` | 0.6.1 | 拖拽需真实鼠标事件 |
| ~~`vxe-pc-ui`~~ | ~~4.21.30~~ | ❌ **不要与 vxe-table 同时 app.use()**（页面挂死） |
| ~~`vxe-tooltip`~~ | — | ❌ npm 上不存在 |

**构建产物**：JS 628 KB（gzip 199 KB），CSS 151 KB（gzip 23 KB）。
不含 vxe-pc-ui 时体积合理。

---

## 7. 对任务与人天的影响

| 项 | 变化 |
|---|---|
| T3 人天 | 3.75 保持。V1 提前暴露 3 个坑，避免 T3 中途返工，**实际是净节省** |
| V1 人天 | 0.25 实际花约 0.5（含 3 个坑的定位与绕过） |
| 版本锁 | `07` 的 vxe-table 4.24.17 → **4.24.16**，并补 `@vxe-ui/core` |
| 新增验收 | T3 必须验证：① tooltip 用 `title` 模式 ② 不注册 `VxeTooltip` ③ naive-ui 组件已 import |

---

## 8. 复现方式

spike 代码在 `/tmp/v1-spike/`（临时目录，不入库）：

```sh
cd /tmp/v1-spike
npm install --registry=https://registry.npmmirror.com \
  vue@3.5.47 naive-ui@2.45.3 vxe-table@4.24.16 @vxe-ui/core vue-draggable-plus@0.6.1
npx vite build && npx vite preview --port 5199
node probe3.mjs   # 叠层 + 拖拽验证
```

关键验证脚本 `probe3.mjs` 用真实鼠标事件测拖拽、用 `elementFromPoint` 测叠层命中。

---

## 9. V1 未能验证的

1. **大量数据下的表格性能**（虚拟滚动）—— 本次只有 3 行，未测。
2. **移动端/窄屏**下的叠层 —— 未测（本期不做移动端）。
3. **vxe-table 可编辑行**与 naive-ui 表单组件的组合 —— 未测。T3 若要做行内编辑需再验。
4. **暗色主题**下两套 UI 的变量冲突 —— 未测（本期可先不做暗色）。
