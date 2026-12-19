# 字体素材与许可

本仓库的品牌图形（`docs/assets/` 下的 SVG）里的笔刷字形，由下列开源字体**转曲（转成路径）**生成。
转曲之后，字体文件本身不再是运行时依赖，但许可条款仍随图形一并适用。

| 字体 | 用途 | 许可 | 版权 | 许可正文 |
|---|---|---|---|---|
| **Cookie**（Ania Kruk，2011） | `logo-wordmark*.svg`、`logo-symbol*.svg`、`readme-header-*.svg` 里的全部笔刷字形 | SIL Open Font License 1.1 | Copyright (c) 2011 by Ania Kruk (hello@aniakruk.com)，保留字体名 "Cookie" | [`OFL-Cookie.txt`](OFL-Cookie.txt) |

## 为什么选 Cookie

参考图形用的是一支连笔笔刷体。Cookie 是 Google Fonts 里 **OFL 授权**、连笔、笔画对比接近参考的那一支。
选型不是靠肉眼比对：把参考图与 358 个 OFL 手写/书法字体族逐个渲染成位图，
按 x 高度归一化后做形状 IoU 比对，Cookie 的匹配度（0.43 / 0.56）是同批里的第一，且领先第二名约 1.75 倍。

## 使用约束

- SIL OFL 1.1 允许用于商标与 logo，无需额外授权。
- OFL 禁止**单独出售字体文件本身**；把字形转曲后做成图形不受此限。
- 若后续要用字体做**可编辑的文本**（而不是已转曲的图形），需要把字体文件随应用分发，并保留 OFL 正文与版权声明。
- Reserved Font Name "Cookie"：不得**单独**使用 "Cookie" 这个名字为修改版命名。本仓库的图形叫 "you.zi"，不受此限。

## 其他字体的许可

本仓库正文与界面使用 **Inter**（SIL OFL 1.1，见 `frontend/package.json` 的 `@fontsource-variable/inter`），
中文回退到系统字体（PingFang SC / 微软雅黑 / system-ui）。
系统字体随操作系统分发，本仓库不分发其文件。
