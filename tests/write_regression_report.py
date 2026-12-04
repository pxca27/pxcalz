"""Publish the observed test results without implying acoustic verification."""
from pathlib import Path
import json
import re


def main():
    root = Path(__file__).resolve().parents[1]
    cases = []
    labels = [('kugou', '酷狗音乐 20.1.01.27691'), ('Tencent_QQMusic', 'QQ 音乐 22.82'), ('cloudmusic_exe', '网易云音乐 3.1.44.205670')]
    text = ['# 验证记录（2026-12-04）',
            '本文记录本机 Windows 11 x64 实际运行结果。每个播放器随机切换 10 首；歌词获取时可以暂停，拖动后播放约 4 秒，未整首播放。播放器依次测试，其他播放器暂停。',
            '**验证范围：** 歌词获取、使用原生时间戳、拖动进度响应、实际渲染当前句、滚动和逐字颜色变化。**没有完成歌声与歌词的声学逐字对齐测量，不能把通过结果解释为零延迟。**',
            '拖动误差是本机确认进度与鼠标目标之差，并非歌声同步误差。帧步长受系统调度和测试循环间隔影响；发生范围变化时会重新按当前试听范围拖动，并明确记录。',
            '## 每个播放器的最后一轮',
            '| 播放器 | 曲目数 | 程序检查通过 | 歌词获取 | 最大确认进度误差 |',
            '| --- | ---: | ---: | ---: | ---: |']
    data_by_player = []
    for name, label in labels:
        data = json.loads((root / 'build/30-song-regression' / (name + '.json')).read_text('utf-8'))
        assert len(data) == 10, (name, len(data))
        data_by_player.append((label, data))
        text.append(f"| {label} | {len(data)} | {sum(bool(row.get('passed')) for row in data)}/10 | {sum(bool(row.get('lyric_lines')) for row in data)}/10 | {max(row.get('seek_error',0) for row in data):.3f} 秒 |")
    for label, data in data_by_player:
        text += ['\n## ' + label, '| 歌曲 / 歌手 | 歌词来源 | 行数 | 拖动误差 | 检查 |', '| --- | --- | ---: | ---: | --- |']
        for row in data:
            status = '通过' if row.get('passed') else '未通过：' + row.get('lyrics_error',row.get('error','进度未持续推进'))
            if row.get('trial_window_changed_during_seek'):
                status += '；试听范围变化后重试'
            title = (row.get('title','未识别') + ' / ' + row.get('artist','')).replace('|',' / ')
            text.append(f"| {title} | {row.get('lyrics_source','未取得')} | {row.get('lyric_lines',0)} | {row.get('seek_error',0):.3f} 秒 | {status.replace('|',' / ')} |")
    online = json.loads((root / 'build/online-cache-regression.json').read_text('utf-8'))
    text += ['\n## 联网歌词回查缓存', '将本机原生缓存复制到临时目录并改成无关文件名，实际联网取得歌词内容，再检查是否恢复本地原始时间轴。', '| 歌曲 | 结果 |', '| --- | --- |']
    text += [f"| {row['title']} | {'通过，恢复原生缓存时间戳' if row['passed'] else row.get('error','失败')} |" for row in online]
    text += ['\n## 其他验证', '- 116 项单元测试通过，覆盖片段匹配、同名错误歌手、录音版本歧义、QRC/YRC、翻译、试听时间轴、前奏调度、重复短句的独立演唱时间、并发缓存保存、退出后迟到任务、原生消息排队、最小化坐标、旧歌曲/试听范围拒绝、暂停状态、不重复补发 seek、刷新率档位 / 旧配置兼容，以及进程发现、无 SMTC 连接控制和未选歌曲时的连接状态。',
             '- Qt 设置、双语布局、翻译开关、进度旧快照回闪、长歌词布局检查通过。',
             '- 媒体进程故障恢复、跨线程回收和退出清理检查通过。',
             '- 便携程序验证了原生歌词与控制状态，发布包不包含语音识别模块或模型。',
             '- 复现《你说》标题在透视下中文与 Jackson 同时变色；改为整行共用字形路径填色后，15 组中英文、重复短句、左右/上下透视像素检查通过，确认只有一个高亮边界。该检查验证绘制，不是声学延迟测量。',
             '- 上述切歌轮次后，《危险派对》原始 QRC 复核发现 20.300～20.556 秒被填入七八行制作信息。按照用户确认的要求，最终版本保留制作信息并单独调度前奏滚动，在第一句原始时间点 20.561 秒到达中间，之后保持原有滚动。前奏中间位置、暂停/回拖、开唱瞬间到位与后续 0.48 秒动画的单元及 Qt 检查通过；该修复后没有重新跑完整 30 首。',
             '- 修复前发现的 QQ 详情页坐标、试听范围变化、歌手别名、客户端缓存晚到等失败保留在本机 build 日志中，报告仅对上述范围作出结论。']
    if (root / 'build/seek-persistence-minimized.json').exists() and (root / 'build/seek-persistence-normal.json').exists():
        text += ['\n## 后续：拖动后持续观察',
                 '这是当前曲目的专项复核，不是重新跑三家各 10 首。主窗口和最小化分别测试播放 / 暂停，每次拖动后观察 10 秒；比较真实媒体快照与渲染位置，不把刚松开鼠标的临时目标当作成功。',
                 '| 播放器 | 窗口状态 | 播放状态 | 观察 | 最大持续进度误差 | 结果 |',
                 '| --- | --- | --- | --- | ---: | --- |']
        for mode in ('normal', 'minimized'):
            for row in json.loads((root / ('build/seek-persistence-' + mode + '.json')).read_text('utf-8')):
                source = {'Tencent.QQMusic':'QQ 音乐','cloudmusic.exe':'网易云音乐','kugou':'酷狗音乐'}.get(row['source'],row['source'])
                text.append(f"| {source} | {'主窗口' if mode == 'normal' else '最小化'} | {'播放' if row.get('playing') else '暂停'} | {row.get('observe_seconds',0):g} 秒 | {row.get('max_persistent_error',0):.3f} 秒 | {'通过' if row['passed'] else '未通过'} |")
        text += ['三家共 12 组持续检查通过。最小化轮结束时一次网易云恢复原进度失败；之后单独复核网易云最小化播放 / 暂停 2 组及结束恢复成功。该失败保留在本机日志，不算作已通过的恢复操作。',
                 '后续 QQ 进一步取消确认慢时的二次 seek，避免声音已前进又被重设到旧目标；暂停恢复移到等待粗粒度进度确认之前，避免等确认期间意外播放。最终追加检查见下列记录。']
        for filename in ('seek-persistence-qq-release-minimized.json','seek-persistence-qq-release-normal.json'):
            path = root / 'build' / filename
            if path.exists():
                data = json.loads(path.read_text('utf-8'))
                text.append(f"- {filename}：{sum(row['passed'] for row in data)}/{len(data)} 组通过，每组观察 10 秒。")
    refresh_path = root / 'build/refresh-regression.json'
    if refresh_path.exists():
        refresh = json.loads(refresh_path.read_text('utf-8'))
        text += ['\n## 后续：屏幕自适应与高帧率',
                 f"本机屏幕 Qt 报告刷新率 {refresh['screen_hz']:.3f} Hz。使用用户现有字体 / 缩放 / 透视 / 高度，构造 120 行中英文歌词及翻译，播放中测量 Qt 实际绘制回调；每项约 3.5 秒，排除开始 0.8 秒。",
                 '| 场景 | 绘制目标 | 实测绘制回调 / 秒 | 平均绘制耗时 |',
                 '| --- | ---: | ---: | ---: |']
        names = {'overlay-60':'歌词手动 60 帧','overlay-180':'歌词手动 180 帧','overlay-auto':'歌词自动',
                 'preview-with-overlay':'预览与歌词同时显示（预览）','overlay-with-preview':'预览与歌词同时显示（歌词）',
                 'preview-alone':'仅预览'}
        for row in refresh['results']:
            text.append(f"| {names.get(row['label'],row['label'])} | {row['target']:.3f} | {row['paint_fps']:.2f} | {row['paint_mean_ms']:.2f} 毫秒 |")
        text += ['自动刷新率变化（模拟屏幕 144→165 Hz）、手动档位覆盖、设置实时预览/恢复、旧配置默认自动、隐藏停止绘制及恢复检查通过。多屏切换接入真实 QWindow.screenChanged；本机仅一台显示器，未做实体双屏验证。',
                 '文字层使用物理像素密度并预留当前句放大，缓存限额 48 MiB；双语/长句布局、固定状态栏与高亮单边界 15 组像素检查通过。以上是程序绘制回调，不是 Windows 合成器实际送屏统计，不保证所有硬件/负载持续达到目标帧率。未重跑三家各 10 首；帧率改动不改变播放器轮询、歌词时间戳或原有滚动时长。']
    clarity_path = root / 'build/text-clarity/results.json'
    if clarity_path.exists():
        clarity = json.loads(clarity_path.read_text('utf-8'))
        text += ['\n## 后续：高帧率文字清晰度修复',
                 '用户反馈透视文字比之前毛糙。复核确认初版缓存直接采样产生锯齿；改为双倍物理像素密度并启用平滑采样，保留原字体、字号、颜色和透视。',
                 '使用华文隶书及中英文混排，在 100%、125%、150%、200% 显示缩放下对照直接矢量绘制。四组像素回归通过；以当前透视模型对照矢量参考，像素总差异较初版缓存明显下降，该指标用于回归比较，不是主观清晰度评分。',
                 '修改后重新运行刷新率基准，上表记录为当前清晰度修复后的结果；15 组逐字颜色边界、长句/双语布局、设置和状态栏交互检查继续通过。']
    native_path = root / 'build/native-connection.json'
    if native_path.exists():
        text += ['\n## 后续：后台进程发现与暂停连接',
                 '本次故障现场：网易云进程与歌曲标题存在，但 Windows 媒体会话列表没有 cloudmusic.exe；其 CEF 无障碍树只有空 Document。重启网易云并使用 --force-renderer-accessibility 后恢复原生控件读取；本机原有桌面/开始菜单快捷方式已追加该参数并保留原参数。',
                 '新版独立扫描三家进程，并使用原生快照作为无媒体会话时的来源。程序打开但暂停时建立连接，可从悬浮控制栏直接播放；没有歌曲标题时保留已连接与真实按钮能力，等待歌曲加载，不伪造时间。',
                 '| 播放器 | 暂停后重新启动监听并连接 | 悬浮按钮开始播放 | 歌词来源 | Windows 媒体会话 |',
                 '| --- | --- | --- | --- | --- |']
        for filename, name in [('native-connection.json', '网易云音乐'), ('native-connection-kugou.json', '酷狗音乐'), ('native-connection-qqmusic.json', 'QQ 音乐')]:
            path = root / 'build' / filename
            if path.exists():
                row = json.loads(path.read_text('utf-8'))
                text.append(f"| {name} | {'通过' if row.get('connected_while_paused') else '未通过'} | {'通过' if row.get('overlay_play_accepted') else '未通过'} | {row.get('lyric_source','未取得')} | {'存在' if row.get('media_session') else '缺失，使用原生后备'} |")
        path = root / 'build/netease-no-smtc-seek.json'
        if path.exists():
            rows = json.loads(path.read_text('utf-8'))
            text.append(f"网易云无媒体会话下，最小化、播放 / 暂停拖动后各持续观察 10 秒：{sum(row['passed'] for row in rows)}/{len(rows)} 组通过，结束恢复成功。最大持续进度误差 {max(row['max_persistent_error'] for row in rows):.3f} 秒，属于控件时间读取误差，不是声学延迟。")
        text += ['三家原生桌面歌词窗口未提供完整正文与逐字时间，本轮没有新增屏幕 OCR 或桌面歌词文字抓取。上述为当前歌曲专项，没有重新跑完整 30 首。QQ 追加检查曾因试听到结尾自动换歌而超时，后续用处于中段的歌曲重新验证通过；不将超时轮次算作通过。']
    text += ['\n## 后续：90° 平面翻转、数值输入、右对齐与更新',
             '左右 / 上下翻转改为真实 ±90°；端点垂直于原平面，不会突然恢复正面。整体倾斜独立旋转完整平面和每个字。取消角度驱动的字体间隔与布局重建，保留双倍物理像素密度文字层。',
             '14 项数值均验证点击数字输入、回车确认、滑块联动；3 个角度的单独归零和全部归零检查通过。回车不会关闭设置。右对齐验证了原文、译文与换行后的共同右边缘，预览及配置往返通过。',
             '8 个视角渲染与 7 组投影后按钮点击检查通过；长歌词、双语颜色、固定背景和四组显示缩放清晰度继续通过。',
             '更新单元测试覆盖正式软件包、仅源码变化、发布说明、草稿/预发布/旧版本、不正确下载链接与分支比较；更新页面分别验证下载按钮禁用/启用。实际联网访问 GitHub 成功，当前仓库没有比此版更新的正式 Release；未在远端发布假版本。']
    path=root/'build/spatial-ui/drag-results.json'
    if path.exists():
        drag=json.loads(path.read_text('utf-8'))
        text.append(f"连续 {drag['samples']} 次滑块变更加同步预览绘制：平均 {drag['mean_ms']:.2f} 毫秒，P95 {drag['p95_ms']:.2f} 毫秒，歌词换行重建 {drag['layout_rebuilds']} 次、行位置重建 {drag['flow_rebuilds']} 次。该微基准不是整屏送屏帧率。")
    path=root/'build/quarter-turn-refresh.json'
    if path.exists():
        data=json.loads(path.read_text('utf-8'))
        for row in data['results']:
            text.append(f"- 当前真实平面投影 {row['label']}：Qt 绘制回调 {row['paint_fps']:.2f}/秒，平均 {row['paint_mean_ms']:.2f} 毫秒；不是合成器送屏统计。")
    path=root/'build/qq-trial-clock.json'
    if path.exists():
        data=json.loads(path.read_text('utf-8'));initial=data['initial']
        text += ['\n## 后续：QQ 试听片段起点',
                 f"本机曲目《{initial['title']}》试听 {initial['duration']:.3f} 秒，QQ 明确片段起点 {initial.get('lyric_offset',0):.3f} 秒。按歌曲/歌手/整曲时长及当前可播放长度核对片段起点，仅添加到歌词时钟；进度条继续使用试听范围。",
                 f"暂停和播放分别拖动后观察 5 秒，{len(data['rows'])} 组通过，最大持续进度目标误差 {max(row['max_progress_error'] for row in data['rows']):.3f} 秒；渲染当前句与对应原始歌词时间戳一致。",
                 '本轮还修复详情页暂停状态下自动隐藏控制条导致第一次拖动失效：先投递悬停等控制条显示，再执行唯一一次点击，不补发第二次 seek。先前失败保留在本地日志。',
                 '非零起点、零起点、不同试听窗口、起点不明、同名版本/歌手/时长不匹配、系统与详情页时长冲突、回拖和换片段重置有单元测试覆盖。没有声学逐字对齐测量；未重新跑三家各 10 首。']
    path=root/'build/qq-trial-minimized-final.json'
    if path.exists():
        rows=json.loads(path.read_text('utf-8'))
        text.append(f"追加 QQ 最小化播放/暂停拖动检查：{sum(row.get('passed',False) and row.get('restore_ok',False) for row in rows)}/{len(rows)} 组通过，各观察 5 秒并恢复原进度/状态。")
    path=root/'build/frozen-verification.json'
    if path.exists():
        frozen=json.loads(path.read_text('utf-8'))
        diagnostic=frozen.get('diagnostics',{})
        text.append(f"最终冻结程序的 {frozen['modules']} 个 app 模块与源码指纹一致，实际程序启动检查退出码 {frozen['smoke_exit']}；曲目《{diagnostic.get('title','')}》取得 {diagnostic.get('lyric_lines',0)} 行 {diagnostic.get('lyric_source','')}，启动日志无 UI 回调异常、崩溃日志为空。")
    path=root/'build/lyric-switch-recovery.json'
    if path.exists():
        data=json.loads(path.read_text('utf-8'))
        text += ['\n## 后续：切歌后歌词自动恢复（1.1.1）',
                 '修复缓存/联网共用任务队列、本地成功后查找标记未清除、酷狗失败不重试，以及快速 A→B→A 时旧本地结果跨歌曲生效的问题。缓存检查和联网重试独立，单轮自动联网查找限时，切歌取消旧请求，失败前再检查新到的缓存。',
                 '10 项专项回归覆盖：缓存晚到无需切回、三家联网失败恢复、本地队列不受两条阻塞联网任务影响、快速切歌拒绝旧结果、等待超时释放、重试退避、取消后停止后续 HTTP、网络异常后缓存恢复、工作任务结束但界面回调尚未到达时安全切歌，以及手动导入不被覆盖。101 项单元测试及 Qt 设置集成通过。',
                 '实际运行完整 Controller，以空软件歌词缓存测试当前酷狗播放器的手动下一首与播到结尾自动下一首；每首得到歌词后继续运行约 3 秒，未整首播放。']
        for row in data['rows']:
            text.append(f"- {'手动下一首' if row['mode']=='next' else '到结尾自动下一首'}《{row['title']}》：新曲元数据到达后 {row['lyric_seconds']:.3f} 秒取得 {row['lines']} 行 {row['source']}，查找状态正常释放。")
        text.append('原曲、进度和播放状态已恢复。本轮实际运行仅酷狗；QQ / 网易云的共同调度使用模拟失败/恢复验证，没有重跑三家各 10 首，也没有声学逐字延迟测量。')
    text += ['\n## 后续：跨电脑连接、自动诊断与通用脚本（1.2.0）',
             '用户视频确认网易云 3.1.19 的浮光状态栏显示等待实时进度：文字获取成功，但控制/时间轴通道未建立。新版将开发机外置启动参数修复移入便携版，增加本机进程版本/权限识别、连接诊断、兼容启动、报告导出及辅助连接自动恢复。',
             '15 项连接专项单元测试覆盖有效系统时间轴不被空控件树覆盖、SMTC 拖进度降级、未知媒体来源选择、进程/安装路径发现、权限差异、启动参数、关闭回托盘不强杀、进程身份变化、进度停滞与暂停区别、自动重连退避、媒体键输入结构及仅由用户操作触发。116 项单元测试通过。',
             'Qt 页面检查覆盖三家连接/诊断/修复入口、报告导出、外部 SMTC 来源和媒体键 JSON 模板。设置/原布局/歌词控制栏集成继续通过。媒体键通过 SendInput 参数与事件序列检查，未在对方电脑验证实际接收对象。',
             '自动脚本实际检测本机三家及其版本、媒体会话、进度与控制；下列为实际读取，不包括主动重启播放器。']
    for filename,label in [('portable-connection-real.json','自动选择'),('portable-netease.json','网易云指定来源'),('portable-qqmusic.json','QQ 指定来源'),('portable-media-keys.json','通用媒体键')]:
        path=root/'build'/filename
        if path.exists():
            data=json.loads(path.read_text('utf-8'))
            text.append(f"- {label}：来源 {data.get('source','')}，有效时间轴 {data.get('timeline_valid',False)}，歌词 {data.get('lyric_lines',0)} 行，来源 {data.get('lyric_source','无')}。")
    text += ['没有系统媒体接口的未知播放器只能降级为媒体键控制，不能保证歌词同步。原生接口仍需相应适配器；未使用猜测的进度作为成功结果。',
             '网易云 3.1.19 尚未在开发机实际安装/验证；本机网易云为 3.1.44，修复流程和模拟故障检查不能代替对方电脑实测。没有重跑三家各 10 首，也未测声学逐字延迟。']
    text += ['\n## 后续：播放中托盘拖动及 QQ 试听同步（1.2.1）',
             '本次按用户最新要求仅修复和验证播放中的托盘定位，不新增暂停时定位兼容。WM_CLOSE 隐藏状态由实际窗口可见性确认，不以最小化代替。每次测试先确认实际位置发生跳转，再持续回读至少 6 秒，拒绝只接受命令但未移动、自然播放经过目标、旧歌词/进度回跳等假阳性。',
             'QQ 使用自身单实例入口唤醒现有客户端，只投递一次原生定位，恢复窗口样式、隐藏和前台窗口；未使用物理鼠标移动、重复补发定位或强制重启播放器。等待期间进度条保持选中位置，收到实际进度后交还真实时钟。',
             'QQ 试听元数据使用备用查询和持久缓存、短间隔重试；托盘冻结的原生时间标签不再覆盖系统实时进度。诊断版本/权限查询移至后台，单个媒体会话空值或异常隔离处理。127 项单元测试通过；界面专项另见本轮日志。']
    for filename,label in [('qq-tray-playing-final.json','QQ 音乐'),('kugou-tray-playing-final.json','酷狗音乐'),('netease-tray-playing-final.json','网易云音乐')]:
        path=root/'build'/filename
        if path.exists():
            rows=json.loads(path.read_text('utf-8'))
            text.append(f"- {label}：{sum(bool(row.get('passed') and row.get('restore_ok',True)) for row in rows)}/{len(rows)} 组通过。")
            for row in rows:
                if 'seek_response_seconds' in row:
                    text.append(f"  曲目《{row.get('title','')}》，目标 {row.get('target',0):.3f} 秒，观察 {row.get('observe_seconds',0):g} 秒，实际定位回读 {row.get('seek_response_seconds')} 秒，定位后的最大播放漂移 {row.get('max_playback_drift')} 秒，恢复结果 {row.get('restore_ok')}。")
    path=root/'build/qq-alignment-121.json'
    if path.exists():
        data=json.loads(path.read_text('utf-8'))
        text.append(f"当前 QQ 试听《{data['title']}》：本地 QRC {data['lines']} 行，明确片段起点 {data['origin']:.3f} 秒；播放中独立读取 SMTC 时间，与歌词时钟比较，最大时钟差 {data['max_clock_error']:.3f} 秒。该数值是软件时间轴差，不是声学逐字延迟。")
    text.append('8 项 Qt 界面专项通过：设置/实时预览、原状态栏与音量控制、翻译同色滚动、空间角度/编辑数值、重复短句单一变色边界、高清文字、多刷新率及连接诊断界面。托盘定位等待 3 秒时不闪回旧进度、真实位置到达后交还时钟、失败超过 5 秒显示真实位置均有界面回归检查。')
    text.append('本轮各家检查当前一首的两次播放中拖动，未重跑三家各 10 首；不是声学逐字延迟测量。QQ 托盘唤醒定位有约 2～4 秒等待，不宣称即时完成，也不宣称所有电脑或播放器版本都已验证。早期失败记录仍保留在开发日志，不作为通过证据。')
    content = '\n\n'.join(text[:5]) + '\n' + '\n'.join(text[5:]) + '\n'
    content = re.sub(r'(?m)^(## .+)\n(?=[|\-])', r'\1\n\n', content)
    (root / '测试记录.md').write_text(content, 'utf-8')
    print('Report generated:', root / '测试记录.md')


if __name__ == '__main__':
    main()
