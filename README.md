# 浮光歌词 · Floating Lyrics

适用于 Windows 的透明悬浮歌词工具，跟随桌面版酷狗显示同步歌词，支持平滑滚动、逐字变色和悬停播放控制。

> **目前仅适配 Windows 桌面版酷狗音乐。** 已在酷狗 **20.1.01.27691** 上验证。其他酷狗版本可能因界面、控件或接口变化而不可用；网易云音乐、QQ 音乐、浏览器、手机版及网页版播放器目前均未适配。代码中保留的 Windows 媒体会话通用读取不代表已支持其他播放器。

![歌词显示](预览/01-仅显示歌词.png)
![悬停控制栏](预览/02-悬停控制栏.png)
![设置与实时预览](预览/03-外观与快捷键.png)

## 使用要求

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10 / 11，64 位；本次本机验证环境为 Windows 11 x64 |
| 音乐播放器 | Windows 桌面版酷狗音乐，已验证版本 20.1.01.27691 |
| 播放状态 | 酷狗正在运行，已打开并播放歌曲，且能向 Windows 提供歌曲信息 |
| 歌词 | 优先读取酷狗本地 KRC 缓存；酷狗需要先加载该歌曲的歌词 |
| 网络 | 获取在线歌词、首次安装开发依赖和下载字体时需要；本地已缓存歌词可离线读取 |
| 便携版 | 完整解压后运行，无需安装 Python、Qt 或字体 |
| 源码开发 | Python 3.12 x64、PowerShell，以及 requirements.txt 中的依赖 |

酷狗窗口最小化时已验证可读取进度。部分版本在完全隐藏、更换皮肤或界面布局后可能无法提供控件，遇到此情况可先恢复酷狗主窗口。不支持 macOS、Linux 或 Windows ARM 的原生运行包。

## 下载与启动

1. 下载项目发布的 **FloatingLyrics-Windows-x64.zip**，完整解压到可写文件夹。
2. 保留 `浮光歌词.exe` 旁的 `_internal` 文件夹和 `portable.flag`，双击 exe 启动。
3. 打开桌面酷狗并播放歌曲，等待酷狗加载歌词。软件会自动读取歌曲信息和实际进度，优先使用酷狗的本地 KRC。
4. 鼠标移入歌词区域显示歌名和控制栏；点设置按钮或双击系统托盘图标打开设置。
5. 默认 **Ctrl + Alt + L** 显示 / 隐藏歌词，可在设置修改；快捷键被占用时会尝试备用组合，并提示实际使用的快捷键。

GitHub 的 **Code → Download ZIP** 下载的是源码，不包含可直接运行的 exe。普通用户请下载便携版；源码用户按下方开发步骤运行。

## 当前功能

- 长歌词自动换行完整显示，逐字变色跨行延续；歌词平滑向上滚动，当前播放句位于歌词区域中间并轻微放大。
- 已播放、未播放颜色独立设置；当前句从左向右填色，KRC 使用逐字时间，普通 LRC 按每句时长推进。
- 状态栏与歌词共用字体、颜色、透明度和透视设置；状态栏固定，平时隐藏，鼠标移入才显示，歌词滚动不遮挡状态栏。
- 上一首、播放 / 暂停、下一首、拖动播放进度。
- 循环按钮依次切换 **列表循环 → 随机播放 → 单曲循环**，图标和提示跟随酷狗实际状态。
- 音量按钮上方显示无背景、无文字的迷你竖向滑条，支持拖动；停在按钮或滑条上滚轮调整，每格 5%。此功能调节 Windows 音量混合器中的酷狗应用音量。
- 状态栏按钮支持悬停提示、高亮、按压反馈；不可用操作显示为灰色。
- 字体、加粗、字号、缩放、行距、独立显示高度、左右 / 上下透视、平面旋转、简体转换。
- 设置页背景铺满且固定，歌词实时预览；单击配置即时预览，确认后应用。
- 数值参数均使用滑块与减号 / 加号按钮，显示当前结果；同步时间每次调整 0.1 秒。支持四种背景、命名配置、导入 / 导出及全局快捷键。
- 锁定与鼠标穿透；可选 RTSS 歌词文本输出。
- 音频及酷狗原生接口放在独立子进程中，故障时自动恢复；主程序退出后子进程自动结束。

**当前版本不提供倍速调节。**

## 常见问题与限制

**酷狗有歌词，悬浮歌词却暂未出现：** 切歌后酷狗可能稍晚才生成本地 KRC，软件会重试读取。若仍无歌词，请确认酷狗本身已加载歌词、恢复酷狗主窗口，再用托盘菜单“重新匹配当前歌词”；也可在设置中搜索或导入 LRC。在线服务可能连接失败或缺少某首歌，不能保证每首歌都有同步歌词。

**歌词变色与演唱有偏差：** 不同录音或歌词版本的时间戳可能不同，可在“歌曲与歌词”中换版本或调整时间。逐字效果取决于 KRC 数据；普通 LRC 没有逐字时间。

**锁定后无法拖动：** 锁定会让歌词区域鼠标穿透。可在上方状态栏或托盘菜单解锁；托盘菜单“将歌词移回主屏幕”可找回窗口。

**任务管理器出现两个同名进程：** 正常运行时，一个负责界面和托盘，另一个负责媒体读取。请通过托盘菜单“退出浮光歌词”正常退出。若仍发生异常，反馈时可提供版本、酷狗版本和日志；日志位置见下节。

软件不通过声音识别歌名，不录音、不读取账号凭据。其他播放器目前未适配。

## 配置与日志

带 `portable.flag` 时，设置、命名配置、歌词缓存及 `app.log` / `crash.log` 存在程序旁的 `用户配置`。删除此标记后改用 `%LOCALAPPDATA%/FloatingLyrics`。打包发布默认不包含个人设置、缓存或日志。

## 源码运行

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe download_fonts.py
.\.venv\Scripts\python.exe run.py --settings
```

四款内置中文字体由脚本从上游下载并保留 OFL 许可，不安装到系统。字体文件不纳入 Git。个人另有授权的 TTF / OTF 可放入便携程序旁的 `字体库`。

## 构建与发布

```powershell
.\build.ps1
.\.venv\Scripts\python.exe package_release.py
```

`dist/浮光歌词/` 是完整便携程序目录，`发布包/` 生成便携 ZIP 和干净源码 ZIP。仅生成源码包可运行：

```powershell
.\.venv\Scripts\python.exe package_release.py --source-only
```

GitHub Actions：进入 **Actions → Build Windows portable → Run workflow** 可构建；推送 `v*` 标签也会触发。工作流仅上传 Actions 产物，不会自动创建 Release。发布时将便携 ZIP 作为 Release 附件；仓库根目录应直接包含 `README.md`、`app/`、`.github/` 等文件，避免额外套一层目录导致 Actions 无法找到文件。

`.gitignore` 已排除虚拟环境、构建产物、字体二进制、个人配置和日志。完整使用说明见 [使用说明.md](使用说明.md)，本次变更见 [CHANGELOG.md](CHANGELOG.md)。

## 验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tests.check_ui
.\.venv\Scripts\python.exe -m tests.check_overlay
.\.venv\Scripts\python.exe -m tests.check_layout
.\.venv\Scripts\python.exe -m tests.check_media_stability
```

UI 测试需要已下载的字体。`check_media_stability` 需要 Windows 媒体环境，验证跨线程内存回收、子进程故障恢复及退出清理。

在已打开酷狗的机器上，可运行 `tests.check_kugou`、`tests.check_seek`、`tests.check_kugou_media` 验证真实控制；测试会暂时改变播放状态、进度、循环或应用音量，并尝试恢复原值。`tests.check_switch` 会切歌，要求列表循环模式。运行这些集成验证时请暂停手动操作播放器。`tests/check_media.py` 是额外的 Windows 媒体会话开发测试，需要单独安装该脚本引用的 WinRT 包，不代表对其他播放器的适配承诺。

## 游戏显示

桌面置顶适合窗口化、无边框全屏。真正独占全屏需另装并运行 [RTSS](https://www.guru3d.com/download/rtss-rivatuner-statistics-server-download/)，且取决于游戏与渲染模式；RTSS 只接收歌词文本，字体、颜色和位置由 RTSS 设置，不应用桌面透视，也没有桌面控制栏。尚未实测具体游戏，不能保证所有游戏兼容。

## 项目结构

```text
app/                 界面、媒体监听、酷狗桥接、歌词与隔离音频读取
tests/               单元、Qt 交互及 Windows / 酷狗集成验证
assets/fonts/        字体许可；字体文件由脚本下载
预览/                 最新界面截图
.github/workflows/   Windows 自动构建
run.py               启动入口
build.ps1            Windows 便携版构建
package_release.py   生成源码包及便携包
```

源码采用 MIT 许可；字体遵循各自附带的 OFL 许可，歌词版权归对应权利人。未核实分发授权的字体不包含在公共源码包或自动构建中。
