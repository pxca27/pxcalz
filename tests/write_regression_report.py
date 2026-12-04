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
    text += ['\n## 其他验证', '- 68 项单元测试通过，覆盖片段匹配、同名错误歌手、录音版本歧义、QRC/YRC、翻译、试听时间轴、前奏调度、重复短句的独立演唱时间、并发缓存保存、退出后迟到任务、原生消息排队、最小化坐标、旧歌曲/试听范围拒绝、暂停状态、不重复补发 seek 和刷新率档位 / 旧配置兼容。',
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
                 '使用华文隶书及中英文混排，在 100%、125%、150%、200% 显示缩放下对照直接矢量绘制。四组像素回归通过；与矢量参考的像素总差异较初版缓存下降约 45%～49%，该指标用于回归比较，不是主观清晰度百分比。',
                 '修改后重新运行刷新率基准，上表记录为当前清晰度修复后的结果；15 组逐字颜色边界、长句/双语布局、设置和状态栏交互检查继续通过。']
    content = '\n\n'.join(text[:5]) + '\n' + '\n'.join(text[5:]) + '\n'
    content = re.sub(r'(?m)^(## .+)\n(?=[|\-])', r'\1\n\n', content)
    (root / '测试记录.md').write_text(content, 'utf-8')
    print('Report generated:', root / '测试记录.md')


if __name__ == '__main__':
    main()
