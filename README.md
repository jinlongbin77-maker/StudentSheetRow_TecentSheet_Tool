<p align="center">
  <img src="assets/app_icon.svg" width="120" alt="应用图标">
</p>

# 学员表格逐行截图工具

> 腾讯文档在线表格 → 一键生成「表头 + 每位学员行」的独立图片

一个面向教师的 Windows 桌面小工具。把腾讯文档表格存进内置文档库，输入工作表名点一下，
就会自动读取学员名单，为每个人生成一张包含完整表头和该学员数据的 PNG，保存到桌面。
**双击 exe 即用，不用装 Python、不用改代码、不用每次改链接。**

![版本](https://img.shields.io/badge/version-v1.0.0-blue) ![平台](https://img.shields.io/badge/platform-Windows%2010%2F11-blue) ![许可证](https://img.shields.io/badge/license-MIT-green)

## 功能特性

- **文档库**：给文档起名字（支持多个别名）保存，以后按名字点选即可截图
- **一键批量截图**：自动识别「姓名」列，逐行生成 `行号_姓名.png`
- **表头工作流**：
  - 自动识别表头（大标题 + 彩色分类行 + 列名行），并按内容定位第一个学员行
  - 表格结构特殊时可手动校准：可视化拖动红线设定表头底边，按文档+工作表分别记忆
- **多视图拼接**：顶部视图取表头、末尾视图取后排学员，一屏装不下也不错位
- **登录态本机保存**：首次微信/QQ 扫码登录，之后免登录
- **独立 exe**：内置文档库，优先用系统自带 Edge，分享给别人只需一个文件

## 快速开始

1. 到 [Releases](../../releases) 下载最新版 `腾讯文档截图工具.exe`（V1.0.0）
2. 双击运行；首次会弹出浏览器，用微信/QQ 扫码登录腾讯文档
3. 左侧「添加」：填文档名字 + 文档链接（`https://docs.qq.com/sheet/...`）
4. 右侧填工作表名（表格底部标签，如 `class4`），点「开始截图」
5. 截图保存在 `桌面\工作表名\`，每张图 = 完整表头 + 该学员那一行

> 详细图文说明见 [docs/使用说明.md](docs/使用说明.md)。

## 分享给别人

只需要把 `腾讯文档截图工具.exe` 发给对方。注意两点：

- 文档分享权限设为「获得链接的人可查看」以上
- 告诉对方文档名字和工作表名（工作表名不含在链接里）

对方第一次运行需自己扫码登录；登录态、文档库都是每台电脑各自一份，不会随软件发送。

## 从源码运行 / 自行打包

```bash
# 环境：Python 3.10+，Windows
pip install playwright pillow pyinstaller
playwright install chromium        # 仅在没有 Edge/Chrome 时需要

python screenshot_app.py            # 启动图形界面
```

打包成 exe（会调用系统 Edge，无需打包浏览器）：

```bash
pyinstaller --noconfirm --clean 腾讯文档截图工具.spec
# 产物在 dist\腾讯文档截图工具.exe
```

图标源文件在 `assets/app_icon.svg`，可用 `python assets/make_icon.py` 重新生成 PNG/ICO，
`python assets/make_social_preview.py` 生成 1280×640 的仓库分享卡片图
（`assets/social_preview.png`，可在仓库 Settings → Social preview 上传）。

## 项目结构

```
.
├── screenshot_app.py           # 图形界面
├── tencent_sheet_screenshot.py # 截图引擎（浏览器 / 表头识别 / 拼接）
├── 腾讯文档截图工具.spec       # PyInstaller 打包配置（含图标）
├── assets/                     # 应用图标（SVG/PNG/ICO/分享卡片图 + 生成脚本）
├── docs/使用说明.md            # 使用者图文说明
└── README.md
```

## 数据说明

- 文档库：`%LOCALAPPDATA%\腾讯文档截图工具\文档库.json`
- 表头校准：`%LOCALAPPDATA%\腾讯文档截图工具\表头设置.json`
- 登录态：`%LOCALAPPDATA%\腾讯文档截图工具\profile`（或旧版 `~\tencent_docs_profile`）

以上均保存在使用者本机，不随软件分发。

## 许可证

[MIT](LICENSE) © 2026
