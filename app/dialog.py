from __future__ import annotations

from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QSignalBlocker, QEvent
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog,
    QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout,
    QHBoxLayout, QLabel, QKeySequenceEdit, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QInputDialog, QPushButton, QScrollArea, QSlider, QAbstractSpinBox,
    QFrame, QSpinBox, QTabWidget, QTextBrowser, QToolButton, QVBoxLayout, QWidget)

from .core import DATA_DIR, Settings, format_time
from .lyrics import Worker
from .fonts import BUILTIN_FAMILIES
from .players import player_name
from .preview_widget import LyricPreview
from .frame_clock import FRAME_RATES
from .build_info import VERSION
from .updates import REPO_URL
from .netease_connection import connection_message, running_client, restart_accessible, launch_accessible
from .connection_widget import ConnectionPanel
from .widgets import DotSlider, ChoiceBox as QComboBox, FontChoiceBox as QFontComboBox

STYLE = """
QDialog { background:#F4F7FA; color:#243447; }
QWidget { color:#263548; font-family:'Microsoft YaHei UI'; font-size:12px; }
QTabWidget::pane { border:1px solid #D6DFE9; border-radius:10px; background:#FFFFFF; }
QTabBar::tab { padding:12px 12px; background:transparent; color:#697A8C; border:0; }
QTabBar::tab:selected { color:#087F6D; border-bottom:3px solid #168E7B; font-weight:600; }
QPushButton { background:#FFFFFF; color:#30455B; border:1px solid #CAD6E2; padding:8px 13px; border-radius:7px; }
QPushButton:hover { background:#EAF7F3; border-color:#209A85; }
QPushButton:disabled { color:#A0ACB9; background:#F1F4F7; }
QPushButton#primary {background:#178D79;color:#FFFFFF;border:1px solid #178D79;font-weight:600;}
QPushButton#primary:hover {background:#117563;}
QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox,QKeySequenceEdit,QFontComboBox {
 background:#FFFFFF; color:#263548; border:1px solid #CCD8E4; border-radius:6px; padding:6px; min-height:22px;
 selection-background-color:#CBEEE5; selection-color:#14594D; }
QLineEdit:focus,QSpinBox:focus,QDoubleSpinBox:focus,QComboBox:focus,QKeySequenceEdit:focus {border:1px solid #209A85;}
QComboBox QAbstractItemView {background:#FFFFFF;color:#263548;selection-background-color:#DEF4ED;border:1px solid #CCD8E4;}
QListWidget {background:#FFFFFF;border:1px solid #D6DFE9;border-radius:8px;padding:5px;}
QListWidget::item {padding:12px 8px;border-bottom:1px solid #E9EEF3;}
QListWidget::item:selected {background:#E4F5EF;color:#116F5F;}
QCheckBox {spacing:8px;}
QCheckBox::indicator {width:16px;height:16px;}
QCheckBox::indicator:unchecked {background:#FFFFFF;border:1px solid #B6C7D5;border-radius:3px;}
QCheckBox::indicator:checked {background:#168E79;border:1px solid #168E79;border-radius:3px;}
QScrollArea {border:0;background:#FFFFFF;}
QWidget#appearanceContent {background:#FFFFFF;}
QFrame#previewCard {background:#FFFFFF;border:1px solid #D6DFE9;border-radius:10px;}
QScrollBar:vertical {background:#F1F4F7;width:8px;border-radius:4px;}
QScrollBar::handle:vertical {background:#B7C7D6;min-height:35px;border-radius:4px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QSlider::groove:horizontal {height:4px;background:#DFE7EE;border-radius:2px;}
QSlider::sub-page:horizontal {background:#219A84;border-radius:2px;}
QSlider::handle:horizontal {width:15px;height:15px;margin:-6px 0;background:#FFFFFF;border:2px solid #19917C;border-radius:9px;}
QSlider::handle:horizontal:hover {background:#D8F5EB;}
QToolTip {background:#FFFFFF;color:#30455B;border:1px solid #CCD8E4;padding:6px;}
QDialog {background:#F3F6FA;}
QWidget {color:#304055;font-size:12px;}
QTabWidget::pane {background:#FFFFFF;border:1px solid #E0E7EF;border-radius:12px;top:8px;}
QTabBar::tab {padding:10px 12px;margin:0 2px 8px 0;border:0;border-radius:8px;color:#728198;background:transparent;}
QTabBar::tab:hover {background:#E8EDF3;color:#354B61;}
QTabBar::tab:selected {background:#DDF2EC;color:#087E68;border:0;font-weight:600;}
QFrame#previewCard {border:1px solid #E0E7EF;border-radius:14px;background:#FFFFFF;}
QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox,QKeySequenceEdit,QFontComboBox {
 background:#F8FAFC;border:1px solid #DDE5EE;border-radius:8px;padding:7px 10px;min-height:22px;
 selection-background-color:#CFEFE6;selection-color:#155C4B;}
QLineEdit:hover,QSpinBox:hover,QDoubleSpinBox:hover,QComboBox:hover {border-color:#B7CCC6;}
QLineEdit:focus,QSpinBox:focus,QDoubleSpinBox:focus,QComboBox:focus,QKeySequenceEdit:focus {border:1px solid #249C81;background:#FFFFFF;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:top right;width:26px;border:none;}
QComboBox::down-arrow {image:none;width:0;height:0;border:none;}
QComboBox QAbstractItemView {padding:6px;border:1px solid #DAE4EC;border-radius:8px;outline:0;selection-background-color:#E3F5EF;}
QPushButton {background:#FFFFFF;border:1px solid #DCE5ED;border-radius:8px;padding:9px 12px;color:#41576D;}
QPushButton:hover {background:#EFF8F5;border-color:#7CBDAE;color:#176E59;}
QPushButton:pressed {background:#DCEFE8;border-color:#249C81;}
QPushButton#primary {background:#138972;border:1px solid #138972;color:#FFFFFF;font-weight:600;}
QPushButton#primary:hover {background:#0E7863;border-color:#0E7863;}
QPushButton#primary:pressed {background:#095F4E;}
QListWidget {background:#F7F9FC;border:1px solid #E1E8EF;border-radius:10px;padding:5px;outline:0;}
QListWidget::item {margin:4px;padding:14px 12px;border:1px solid #E4EAF1;border-radius:9px;background:#FFFFFF;color:#4A5E74;}
QListWidget::item:hover {background:#F0F8F5;border-color:#C6E3D9;}
QListWidget::item:selected {background:#E3F4ED;border:1px solid #6EB9A4;color:#176E57;}
QScrollBar:vertical {width:6px;background:transparent;margin:4px 0;}
QScrollBar::handle:vertical {background:#CBD6E1;border-radius:3px;min-height:42px;}
QScrollBar::handle:vertical:hover {background:#9DB2C2;}
QToolTip {background:#172A3A;color:#F5FAFD;border:0;border-radius:5px;padding:7px 10px;}
QFrame#stepControl {background:#F4F8FA;border:1px solid #DFE7ED;border-radius:8px;}
QLabel#parameterValue {color:#28475A;font-weight:600;background:transparent;}
QToolButton#stepButton {background:transparent;border:0;border-radius:6px;color:#527269;font-size:17px;}
QToolButton#stepButton:hover {background:#DCEFE7;color:#087B61;}
QToolButton#stepButton:pressed {background:#C6E5D9;}
"""


class SettingsDialog(QDialog):
    apply_requested = Signal(object)
    lyric_selected = Signal(object)
    import_requested = Signal(str)
    source_selected = Signal(str)
    reset_requested = Signal()
    preview_requested = Signal(object)
    preview_finished = Signal()
    update_requested = Signal()
    auto_update_changed = Signal(bool)
    reconnect_requested = Signal(str)

    def __init__(self, settings, provider, pool, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.provider, self.pool = provider, pool
        self.setWindowTitle("浮光歌词 · 设置")
        self.setMinimumSize(960, 560)
        self.resize(1120, 750)
        self.setStyleSheet(STYLE)
        self._search_serial = 0
        self._fetch_serial = 0
        self._updating = True
        self._color = settings.color
        self._normal_color = settings.normal_color
        self._sliders = {}
        self._step_controls = {}
        self._zero_buttons = {}
        self._numeric_editors = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 17, 22, 18)
        root.setSpacing(13)
        heading = QLabel("浮光歌词")
        heading.setStyleSheet("font-size:23px;font-weight:600;color:#167E6D;")
        root.addWidget(heading)
        self.subtitle = QLabel("跟随音乐 · 调整你的桌面歌词")
        self.subtitle.setStyleSheet("color:#718094;")
        root.addWidget(self.subtitle)
        self.tabs = QTabWidget()
        self.tabs.setMinimumWidth(450)
        content = QHBoxLayout()
        content.setSpacing(18)
        self._preview_card(content)
        content.addWidget(self.tabs, 4)
        root.addLayout(content, 1)
        self._appearance()
        self._lyrics()
        self._game()
        self._profiles()
        self._about()
        self.connections=ConnectionPanel(self.pool,self.repair_netease)
        self.connections.reconnect_requested.connect(self.reconnect_requested)
        self.connections.source_requested.connect(self._select_connection_source)
        self.tabs.addTab(self.connections,'连接诊断')
        self.tabs.setStyleSheet('QTabBar::tab {padding:10px 6px;margin:0 1px 8px 0;}')
        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color:#137C69;min-height:20px;")
        root.addWidget(self.message)
        buttons = QDialogButtonBox()
        apply = buttons.addButton("应用设置", QDialogButtonBox.ButtonRole.ApplyRole)
        save = buttons.addButton("保存并关闭", QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primary")
        close = buttons.addButton("关闭", QDialogButtonBox.ButtonRole.RejectRole)
        apply.clicked.connect(self.apply)
        save.clicked.connect(self._save_close)
        close.clicked.connect(self.close_preview)
        root.addWidget(buttons)
        self._connect_preview()
        for spin in self.findChildren(QAbstractSpinBox):
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self._updating = False

    def paragraph(self, layout, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color:#6B7C8E;")
        layout.addWidget(label)
        return label

    def _preview_card(self, content):
        card = QFrame()
        card.setObjectName("previewCard")
        card.setMinimumWidth(400)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 17, 16, 16)
        layout.setSpacing(12)
        title = QLabel("歌词实时预览")
        title.setStyleSheet("font-size:17px;font-weight:600;color:#273D52;")
        layout.addWidget(title)
        self.paragraph(layout, "左边看效果，右边调样式。无需播放音乐。")
        self.preview_background = QComboBox()
        self.preview_background.addItems(["示例背景 · 深色桌面", "示例背景 · 明亮山景", "示例背景 · 夜间城市", "示例背景 · 游戏赛道"])
        self.preview_background.setCurrentIndex(3)
        layout.addWidget(self.preview_background)
        self.preview_canvas = LyricPreview(self.settings)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.preview_canvas)
        scroll.setStyleSheet("QScrollArea {background:transparent;border:none;}")
        layout.addWidget(scroll, 1)
        controls = QHBoxLayout()
        self.preview_motion = QCheckBox("播放示例")
        self.preview_current = QCheckBox("预览当前歌曲")
        controls.addWidget(self.preview_motion)
        controls.addStretch()
        controls.addWidget(self.preview_current)
        layout.addLayout(controls)
        self.paragraph(layout, "背景固定显示；调节样式时，上方歌词实时变化。")
        self.preview_background.currentIndexChanged.connect(self._change_background)
        self.preview_motion.toggled.connect(self._change_preview_motion)
        self.preview_current.toggled.connect(self._change_preview_current)
        content.addWidget(card, 5)

    def _change_background(self, index):
        self.preview_canvas.background_style = index
        self.preview_canvas.update()

    def _change_preview_motion(self, checked):
        self.preview_canvas.animate = checked
        self.preview_canvas.update()

    def _change_preview_current(self, checked):
        self.preview_canvas.use_current = checked
        self.preview_canvas.update()

    def percent_control(self, spin, minimum=None, maximum=None, *, reset=False):
        row = QHBoxLayout()
        row.setSpacing(10)
        slider = DotSlider()
        factor = 10 ** spin.decimals() if isinstance(spin, QDoubleSpinBox) else 1
        slider.setRange(round((spin.minimum() if minimum is None else minimum) * factor),
                        round((spin.maximum() if maximum is None else maximum) * factor))
        slider.setValue(round(spin.value() * factor))
        slider.setSingleStep(max(1, round(spin.singleStep() * factor)))
        slider.setMinimumWidth(70 if reset else 90)
        slider.valueChanged.connect(lambda value: spin.setValue(value / factor) if factor != 1 else spin.setValue(value))
        def update_slider(value):
            unit = round(value * factor)
            with QSignalBlocker(slider):
                slider.setRange(min(slider.minimum(), unit), max(slider.maximum(), unit))
                slider.setValue(unit)
        spin.valueChanged.connect(update_slider)
        # Commit typed numbers on Enter/focus loss, using the same bounds and
        # signals as the slider and fine-adjustment buttons.
        spin.setKeyboardTracking(False)
        for editor in (spin, spin.lineEdit()):
            self._numeric_editors[editor] = spin
            editor.installEventFilter(self)
        spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        row.addWidget(slider, 1)
        group = QFrame()
        group.setObjectName("stepControl")
        group.setFixedSize(146, 36)
        group_layout = QHBoxLayout(group)
        group_layout.setContentsMargins(3, 2, 3, 2)
        group_layout.setSpacing(0)
        less, more = QToolButton(), QToolButton()
        less.setText("−")
        more.setText("+")
        for button, label in ((less, "减小"), (more, "增大")):
            button.setObjectName("stepButton")
            button.setFixedSize(24, 28)
            button.setAutoRepeat(True)
            button.setAutoRepeatInterval(70)
            button.setToolTip(label)
        result = spin
        result.setObjectName("parameterValue")
        result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        result.setMinimumWidth(88)
        result.setStyleSheet("QAbstractSpinBox {background:transparent;border:0;padding:0;min-height:24px;font-weight:600;} QAbstractSpinBox:focus {background:#FFFFFF;border:1px solid #249C81;border-radius:4px;}")
        result.setToolTip("点击数值直接输入，按回车或移开焦点确认；也可拖动滑块或使用 ± 微调。")
        less.clicked.connect(lambda: spin.setValue(max(spin.minimum(), spin.value() - spin.singleStep())))
        more.clicked.connect(lambda: spin.setValue(min(spin.maximum(), spin.value() + spin.singleStep())))
        for widget in (less, result, more):
            group_layout.addWidget(widget)
        row.addWidget(group)
        if reset:
            zero = QToolButton()
            zero.setText("归零")
            zero.setStyleSheet("QToolButton {background:#EDF6F2;color:#167E6D;border:1px solid #C9E4D9;border-radius:6px;padding:6px;} QToolButton:hover {background:#DBEFE5;} QToolButton:pressed {background:#C5E4D6;}")
            zero.setToolTip("将这一项角度恢复为 0°")
            zero.clicked.connect(lambda: spin.setValue(0))
            row.addWidget(zero)
            self._zero_buttons[spin] = zero
        self._sliders[spin] = slider
        self._step_controls[spin] = (less, result, more)
        return row

    def eventFilter(self, watched, event):
        spin = self._numeric_editors.get(watched)
        if spin is not None and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                spin.interpretText()
                spin.selectAll()
                return True  # Enter confirms the number, not the dialog button.
            if event.key() == Qt.Key.Key_Escape:
                spin.lineEdit().setText(spin.prefix() + spin.textFromValue(spin.value()) + spin.suffix())
                spin.clearFocus()
                return True
        return super().eventFilter(watched, event)

    def _about(self):
        tab=QWidget()
        layout=QVBoxLayout(tab)
        layout.setContentsMargins(20,20,20,20)
        title=QLabel('浮光歌词 · '+VERSION)
        title.setStyleSheet('font-size:20px;font-weight:600;color:#167E6D;')
        layout.addWidget(title)
        author=QLabel('原创者：离之忧\n抖音号：1106324393')
        author.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        author.setStyleSheet('font-size:15px;line-height:1.6;padding:12px 0;')
        layout.addWidget(author)
        self.auto_update=QCheckBox('自动检查更新并通知')
        self.auto_update.setChecked(True)
        self.auto_update.toggled.connect(self.auto_update_changed)
        layout.addWidget(self.auto_update)
        self.update_status=QLabel('更新来源：'+REPO_URL)
        self.update_status.setWordWrap(True)
        layout.addWidget(self.update_status)
        self.update_notes=QTextBrowser()
        self.update_notes.setOpenExternalLinks(False)
        self.update_notes.setStyleSheet('QTextBrowser {background:#F8FAFC;border:1px solid #DDE5EE;border-radius:8px;padding:10px;}')
        self.update_notes.setPlainText('检查更新后，这里会显示新版功能与修复内容。')
        layout.addWidget(self.update_notes,1)
        row=QHBoxLayout()
        self.check_update_button=QPushButton('检查更新')
        self.check_update_button.clicked.connect(lambda:self.update_requested.emit())
        row.addWidget(self.check_update_button)
        self.download_update_button=QPushButton('下载新版 Windows 软件包')
        self.download_update_button.setEnabled(False)
        self.download_update_button.clicked.connect(self._download_update)
        row.addWidget(self.download_update_button)
        layout.addLayout(row)
        self.paragraph(layout,'下载解压后，退出旧版并替换程序文件，保留“用户配置”文件夹；无需安装 Python 或重新部署。')
        self._update_url=''
        self.tabs.addTab(tab,'关于与更新')

    def _download_update(self):
        if self._update_url:
            QDesktopServices.openUrl(QUrl(self._update_url))

    def set_update_result(self,result):
        self.check_update_button.setEnabled(True)
        self.update_status.setText(result['title'])
        # Plain text prevents release notes from loading remote images or HTML.
        self.update_notes.setPlainText(result.get('notes',''))
        self._update_url=result.get('url','') if result.get('kind')=='release' else ''
        self.download_update_button.setEnabled(bool(self._update_url))

    def _appearance(self):
        tab = QWidget()
        tab.setObjectName("appearanceContent")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 18, 20, 18)
        form = QFormLayout()
        form.setSpacing(13)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.font = QFontComboBox()
        self.font.setCurrentFont(QFont(self.settings.font_family))
        form.addRow("歌词字体", self.font)
        self.font_library = QComboBox()
        self.font_library.addItem("选择软件自带的字体…", "")
        for family in BUILTIN_FAMILIES:
            self.font_library.addItem(family, family)
            self.font_library.setItemData(self.font_library.count() - 1, QFont(family, 12), Qt.ItemDataRole.FontRole)
        self.font_library.currentIndexChanged.connect(self._library_selected)
        form.addRow("自带字体库", self.font_library)
        self.frame_rate = QComboBox()
        self.frame_rate.addItem("自动跟随屏幕", 0)
        for rate in FRAME_RATES[1:]:
            self.frame_rate.addItem(f"{rate} 帧", rate)
        self.frame_rate.setCurrentIndex(max(0, self.frame_rate.findData(self.settings.frame_rate)))
        self.frame_rate.setToolTip("自动跟随窗口所在屏幕的刷新率，换屏时更新；手动档位设置绘制目标。实际帧率取决于屏幕、系统和绘制负载。")
        form.addRow("画面刷新率", self.frame_rate)
        self.size = QSpinBox()
        self.size.setRange(14, 64)
        self.size.setValue(self.settings.font_size)
        self.size.setSuffix(" px")
        font_row = QHBoxLayout()
        font_row.addLayout(self.percent_control(self.size), 1)
        self.bold = QCheckBox("加粗")
        self.bold.setChecked(self.settings.bold)
        font_row.addWidget(self.bold)
        form.addRow("文字大小", font_row)
        self.scale = QSpinBox()
        self.scale.setRange(25, 300)
        self.scale.setSuffix(" %")
        self.scale.setValue(round(self.settings.scale * 100))
        form.addRow("歌词整体缩放", self.percent_control(self.scale))
        self.line_spacing = QSpinBox()
        self.line_spacing.setRange(110, 300)
        self.line_spacing.setSuffix(" %")
        self.line_spacing.setValue(round(self.settings.line_spacing * 100))
        form.addRow("上下行距", self.percent_control(self.line_spacing))
        self.letter_spacing = QDoubleSpinBox()
        self.letter_spacing.setRange(0, 12)
        self.letter_spacing.setDecimals(1)
        self.letter_spacing.setSingleStep(.5)
        self.letter_spacing.setSuffix(" px")
        self.letter_spacing.setValue(self.settings.letter_spacing)
        self.letter_spacing.setToolTip("增加字之间的距离；大角度透视会另外自动补偿。原文和翻译一起生效。")
        form.addRow("文字字距", self.percent_control(self.letter_spacing))
        self.area_height = QSpinBox()
        self.area_height.setRange(210, 1600)
        self.area_height.setSuffix(" px")
        self.area_height.setValue(self.settings.height)
        self.area_height.setToolTip("仅改变显示区域高度，字号和缩放比例保持不变。也可拖动歌词窗口下边缘。")
        form.addRow("显示区域高度", self.percent_control(self.area_height))
        self.lines = QSpinBox()
        self.lines.setRange(1, 11)
        self.lines.setValue(self.settings.lines)
        form.addRow("最多显示行数", self.percent_control(self.lines))
        self.opacity = QSpinBox()
        self.opacity.setRange(0, 100)
        self.opacity.setSuffix(" %")
        self.opacity.setValue(self.settings.opacity)
        form.addRow("文字不透明度", self.percent_control(self.opacity))
        self.alignment = QComboBox()
        self.alignment.addItem("左对齐（参考图片）", "left")
        self.alignment.addItem("居中", "center")
        self.alignment.addItem("右对齐", "right")
        self.alignment.setCurrentIndex({"left": 0, "center": 1, "right": 2}.get(self.settings.alignment, 0))
        form.addRow("对齐方式", self.alignment)
        views = QHBoxLayout()
        for label, yaw, pitch in (("墙面", 55, 0), ("地板", 0, -55), ("天花板", 0, 55)):
            button = QPushButton(label)
            button.setToolTip("切换空间透视，保留整体倾斜和文字字距。")
            button.clicked.connect(lambda checked=False, y=yaw, p=pitch: self.set_spatial_view(y, p))
            views.addWidget(button)
        form.addRow("空间视角", views)
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-360, 360)
        self.angle.setDecimals(1)
        self.angle.setSingleStep(.1)
        self.angle.setSuffix(" °")
        self.angle.setValue(self.settings.angle)
        self.angle.setToolTip("独立调整整块歌词在画面内的斜向角度；可与墙面、地板、天花板透视组合，0° 为水平。")
        form.addRow("整体倾斜", self.percent_control(self.angle, reset=True))
        self.perspective = QSpinBox()
        self.perspective.setRange(-90, 90)
        self.perspective.setSuffix(" °")
        self.perspective.setValue(self.settings.perspective)
        self.perspective.setToolTip("真实旋转歌词平面，向左或向右最多 90°；90° 时与原平面垂直，从正面看仅剩侧边。")
        form.addRow("左右翻转", self.percent_control(self.perspective, reset=True))
        self.vertical_perspective = QSpinBox()
        self.vertical_perspective.setRange(-90, 90)
        self.vertical_perspective.setSuffix(" °")
        self.vertical_perspective.setValue(self.settings.vertical_perspective)
        self.vertical_perspective.setToolTip("向上或向下真实旋转最多 90°，形成地板或天花板视角；90° 时与原平面垂直。")
        form.addRow("上下翻转", self.percent_control(self.vertical_perspective, reset=True))
        reset_perspective = QPushButton("角度全部归零")
        reset_perspective.clicked.connect(self.reset_perspective)
        form.addRow("", reset_perspective)
        colors = QHBoxLayout()
        self.highlight_button = QPushButton("已播放颜色")
        self.normal_button = QPushButton("未播放颜色")
        self.highlight_button.setToolTip("已唱过的整句及当前句已唱过的部分使用此颜色。")
        self.normal_button.setToolTip("尚未播放的歌词及当前句未唱到的部分使用此颜色。")
        self.highlight_button.clicked.connect(lambda: self.choose_color(True))
        self.normal_button.clicked.connect(lambda: self.choose_color(False))
        self._update_color_buttons()
        colors.addWidget(self.highlight_button)
        colors.addWidget(self.normal_button)
        form.addRow("文字颜色", colors)
        self.shortcut = QKeySequenceEdit(QKeySequence(self.settings.shortcut))
        self.shortcut.setMaximumSequenceLength(1)
        form.addRow("显示 / 隐藏快捷键", self.shortcut)
        self.locked = QCheckBox("锁定位置，并让鼠标穿透歌词区域")
        self.locked.setChecked(self.settings.locked)
        form.addRow("位置锁定", self.locked)
        self.simplified = QCheckBox("自动将繁体歌词转为简体")
        self.simplified.setChecked(self.settings.simplified)
        form.addRow("歌词文字", self.simplified)
        self.translation = QCheckBox("显示歌词翻译")
        self.translation.setChecked(self.settings.translation)
        form.addRow("歌词翻译", self.translation)
        self.x_position = QSpinBox()
        self.y_position = QSpinBox()
        for spin in (self.x_position, self.y_position):
            spin.setRange(-32768, 32767)
            spin.setSuffix(" px")
        self.x_position.setValue(self.settings.x)
        self.y_position.setValue(self.settings.y)
        screens = self.screen().virtualGeometry()
        form.addRow("左右位置 X", self.percent_control(self.x_position,
            min(screens.left() - self.settings.width, self.settings.x), max(screens.right(), self.settings.x)))
        form.addRow("上下位置 Y", self.percent_control(self.y_position,
            min(screens.top() - self.settings.height, self.settings.y), max(screens.bottom(), self.settings.y)))
        layout.addLayout(form)
        self.paragraph(layout, "歌名与播放控制栏仅在鼠标靠近时出现。拖动歌词可上下、左右移动，右下角可整体缩放，Ctrl + 滚轮调整字号。Y 越小歌词越靠上；旋转角度 0° 为水平。大角度时可调整字号、缩放比例和显示行数。")
        reset = QPushButton("将歌词移回主屏幕")
        reset.clicked.connect(self.reset_requested)
        layout.addWidget(reset)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(tab)
        self.tabs.addTab(scroll, "外观与快捷键")
        # Font names must not force the form wider than its available column.
        for combo in (self.font, self.font_library, self.alignment):
            combo.setMinimumContentsLength(6)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumWidth(0)

    def _lyrics(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(18, 18, 18, 18)
        source_row = QHBoxLayout()
        source_row.addWidget(QLabel("监听播放器"))
        self.sources = QComboBox()
        self.sources.addItem("自动选择正在播放的播放器", "")
        self.sources.currentIndexChanged.connect(lambda: self.source_selected.emit(self.sources.currentData() or ""))
        source_row.addWidget(self.sources, 1)
        layout.addLayout(source_row)
        self.connection_status=QLabel('')
        self.connection_status.setWordWrap(True)
        self.connection_status.setStyleSheet('color:#A66A26;')
        layout.addWidget(self.connection_status)
        self.repair_netease_button=QPushButton('修复网易云连接')
        self.repair_netease_button.clicked.connect(self.repair_netease)
        self.repair_netease_button.setToolTip('以兼容模式启动网易云，开放歌词同步需要的进度和播放控件。')
        layout.addWidget(self.repair_netease_button)
        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("输入歌名和歌手，匹配其他歌词版本")
        self.query.returnPressed.connect(self.search)
        row.addWidget(self.query, 1)
        self.search_button = QPushButton("搜索歌词")
        self.search_button.clicked.connect(self.search)
        row.addWidget(self.search_button)
        layout.addLayout(row)
        self.results = QListWidget()
        self.results.itemDoubleClicked.connect(lambda item: self.use_selection())
        layout.addWidget(self.results, 1)
        self.search_status = QLabel("支持酷狗、QQ音乐和网易云音乐，跟随当前播放歌曲；支持逐字歌词，不录制音频。")
        self.search_status.setWordWrap(True)
        self.search_status.setStyleSheet("color:#718094;")
        layout.addWidget(self.search_status)
        actions = QHBoxLayout()
        self.use_button = QPushButton("使用选中歌词")
        self.use_button.clicked.connect(self.use_selection)
        actions.addWidget(self.use_button)
        load = QPushButton("导入本地 LRC / TXT")
        load.clicked.connect(self.choose_file)
        actions.addWidget(load)
        layout.addLayout(actions)
        form = QFormLayout()
        self.offset = QDoubleSpinBox()
        self.offset.setRange(-300, 300)
        self.offset.setSingleStep(.1)
        self.offset.setDecimals(1)
        self.offset.setSuffix(" 秒")
        self.offset.setValue(self.settings.offset)
        form.addRow("同步时间微调", self.percent_control(self.offset))
        self.auto_sync = QCheckBox("自动校准歌词同步")
        self.auto_sync.setChecked(self.settings.auto_sync)
        self.auto_sync.setToolTip("自动补偿播放器进度采样与传递延迟；暂停、切歌和拖动后重新校准。歌词版本的固有时间差仍需原始歌词或手动微调。")
        form.addRow("自动同步", self.auto_sync)
        layout.addLayout(form)
        self.paragraph(layout, "正数：歌词提前；负数：歌词延后。带时间轴的歌词自动跟随播放器进度；纯文本歌词可滚轮浏览。播放器不提供歌名或进度时，导入后使用手动计时，需要从歌曲开头对齐。")
        self.tabs.addTab(tab, "歌曲与歌词")

    def update_connection(self,snapshot):
        self.connection_status.setText(connection_message(snapshot))
        if hasattr(self,'connections'):
            self.connections.set_snapshot(snapshot)

    def _select_connection_source(self,source):
        index=self.sources.findData(source)
        if index<0:
            self.sources.addItem('系统媒体键（通用）' if source=='system-media-keys' else source,source)
            index=self.sources.count()-1
        with QSignalBlocker(self.sources):
            self.sources.setCurrentIndex(index)
        self.source_selected.emit(source)

    def repair_netease(self):
        try:
            client=running_client()
            state=DATA_DIR/'netease-connection.json'
            executable=client['exe'] if client else ''
            if not executable:
                try:
                    executable=json.loads(state.read_text('utf-8')).get('executable','')
                except (OSError,ValueError,TypeError):
                    pass
            if not executable or not Path(executable).is_file():
                executable,_=QFileDialog.getOpenFileName(self,'选择网易云 cloudmusic.exe','','网易云程序 (cloudmusic.exe)')
            if not executable:
                return
            if Path(executable).name.lower()!='cloudmusic.exe':
                raise ValueError('请选择网易云安装目录中的 cloudmusic.exe。')
            if client and QMessageBox.question(self,'修复网易云连接',
                    '需要退出并以兼容模式重新打开网易云，当前播放会中断。\n'
                    '如果关闭后仍在托盘，请从网易云托盘菜单选择“退出”，再点击修复。\n是否继续？',
                    QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
                return
            DATA_DIR.mkdir(parents=True,exist_ok=True)
            state.write_text(json.dumps(dict(executable=executable),ensure_ascii=False),'utf-8')
            self.repair_netease_button.setEnabled(False)
            self.connection_status.setText('正在修复网易云连接…')
            worker=Worker(restart_accessible,client) if client else Worker(launch_accessible,executable)
            worker.signals.done.connect(lambda _:self._repair_finished('已用兼容模式启动网易云。播放一首歌曲后检查进度；下次也可用此按钮启动。'))
            worker.signals.failed.connect(self._repair_finished)
            self.pool.start(worker)
        except (OSError,ValueError,RuntimeError) as exc:
            self._repair_finished(str(exc))

    def _repair_finished(self,message):
        self.repair_netease_button.setEnabled(True)
        self.connection_status.setText(message)
        self.message.setText(message)

    def _game(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel("游戏中继续看歌词")
        title.setStyleSheet("font-size:18px;font-weight:600;")
        layout.addWidget(title)
        self.paragraph(layout, "窗口化 / 无边框全屏：直接使用桌面悬浮歌词，建议锁定位置。歌词始终置顶，锁定后不会抢走游戏的鼠标操作。")
        self.rtss = QCheckBox("启用 RTSS 游戏内歌词输出")
        self.rtss.setChecked(self.settings.rtss)
        layout.addWidget(self.rtss)
        form = QFormLayout()
        self.rtss_lines = QSpinBox()
        self.rtss_lines.setRange(1, 5)
        self.rtss_lines.setValue(self.settings.rtss_lines)
        form.addRow("游戏内最多显示行数", self.percent_control(self.rtss_lines))
        layout.addLayout(form)
        self.rtss_status = QLabel("未检测")
        self.rtss_status.setWordWrap(True)
        self.rtss_status.setStyleSheet("color:#137C69;")
        layout.addWidget(self.rtss_status)
        self.paragraph(layout, "独占全屏需要另行安装并运行 RivaTuner Statistics Server（RTSS）。本软件通过 RTSS 的共享内存发送歌词，游戏内实际显示由 RTSS 完成。")
        self.paragraph(layout, "在 RTSS 中启用 Show On-Screen Display，并按游戏建立配置；游戏内的位置、字号、颜色和中文字体在 RTSS 中设置。桌面歌词的角度、字体和透明度预设用于桌面悬浮模式；RTSS 模式只输出歌词文本。显示/隐藏快捷键同时控制两种输出。")
        self.paragraph(layout, "《地平线 6》及其他游戏是否允许 RTSS 叠加，需要以游戏实测为准；反作弊、渲染 API 或游戏限制可能阻止显示。未兼容时请改用无边框全屏。本软件不会自动修改游戏或绕过反作弊。")
        link = QPushButton("打开 RTSS 下载页面")
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://www.guru3d.com/download/rtss-rivatuner-statistics-server-download/")))
        layout.addWidget(link)
        layout.addStretch()
        self.tabs.addTab(tab, "游戏内显示")

    def _profiles(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(20, 20, 20, 20)
        heading = QLabel("保存你的每一种使用习惯")
        heading.setStyleSheet("font-size:18px;font-weight:600;")
        layout.addWidget(heading)
        self.paragraph(layout, "单击配置，左侧立即预览；点击“使用选中配置”正式切换。可为桌面或游戏分别保存不同样式。")
        self.profile_list = QListWidget()
        layout.addWidget(self.profile_list, 1)
        row = QHBoxLayout()
        for title, callback in [("另存为配置…", self.save_profile), ("使用选中配置", self.load_profile), ("删除配置", self.delete_profile)]:
            button = QPushButton(title)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        row = QHBoxLayout()
        for title, callback in [("导出当前配置…", self.export_profile), ("导入配置文件…", self.import_profile)]:
            button = QPushButton(title)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.paragraph(layout, "配置会记住字体、加粗、字号、缩放、行距、颜色、透明度、角度、显示高度、屏幕位置、锁定与快捷键。配置不包含字体文件与歌词缓存；导入其他电脑的配置时，需同时准备相应字体。")
        self.profile_list.itemDoubleClicked.connect(lambda item: self.load_profile())
        self.profile_list.currentItemChanged.connect(self.preview_profile)
        self.tabs.currentChanged.connect(self._profile_tab_changed)
        self.tabs.addTab(tab, "配置管理")
        self.refresh_profiles()

    def refresh_profiles(self):
        self.profile_list.clear()
        directory = DATA_DIR / "profiles"
        for path in sorted(directory.glob("*.json")):
            try:
                data = json.loads(path.read_text("utf-8"))
                settings = Settings.from_dict(data["settings"])
                name = data["name"]
                if not isinstance(name, str):
                    continue
                item = QListWidgetItem(f"{name}\n{settings.font_family} · {settings.font_size}px · {round(settings.scale * 100)}% · {settings.angle}°")
                item.setData(Qt.ItemDataRole.UserRole, str(path))
                self.profile_list.addItem(item)
            except (OSError, ValueError, KeyError, TypeError):
                continue

    def preview_profile(self, item=None, previous=None):
        if self._updating:
            return
        item = item or self.profile_list.currentItem()
        if not item:
            self.preview_canvas.set_settings(self.collect_values())
            return
        try:
            data = json.loads(Path(item.data(Qt.ItemDataRole.UserRole)).read_text("utf-8"))
            values = Settings.from_dict(data["settings"])
            self.preview_canvas.set_settings(values)
            self.message.setText("预览配置：" + str(data["name"]) + " · 点击“使用选中配置”应用。")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.message.setText("无法预览配置：" + str(exc))

    def _profile_tab_changed(self, index):
        if self._updating:
            return
        if index == self.tabs.indexOf(self.profile_list.parentWidget()):
            self.preview_profile()
        else:
            self.preview_canvas.set_settings(self.collect_values())

    def save_profile(self):
        name, accepted = QInputDialog.getText(self, "保存为独立配置", "配置名称，例如：地平线 / 日常桌面")
        if not accepted or not name.strip():
            return
        name = name.strip()[:60]
        try:
            values = self.collect_values()
            Settings.from_dict(asdict(values))
            directory = DATA_DIR / "profiles"
            directory.mkdir(parents=True, exist_ok=True)
            key = hashlib.sha256(name.casefold().encode("utf-8")).hexdigest()[:24]
            path = directory / f"{key}.json"
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"name": name, "settings": asdict(values)}, ensure_ascii=False, indent=2), "utf-8")
            temporary.replace(path)
            self.refresh_profiles()
            self.message.setText(f"已保存独立配置：{name}")
        except (OSError, ValueError) as exc:
            self.message.setText("保存配置失败：" + str(exc))

    def load_profile(self):
        item = self.profile_list.currentItem()
        if not item:
            self.message.setText("请先选中一套配置。")
            return
        try:
            data = json.loads(Path(item.data(Qt.ItemDataRole.UserRole)).read_text("utf-8"))
            values = Settings.from_dict(data["settings"])
            self.apply_requested.emit(values)
            if self.message.text().startswith("无法保存"):
                return
            self.refresh(values, {})
            self.message.setText("已切换并保存配置：" + data["name"])
        except (OSError, ValueError, KeyError) as exc:
            self.message.setText("无法读取配置：" + str(exc))

    def delete_profile(self):
        item = self.profile_list.currentItem()
        if item:
            try:
                path = Path(item.data(Qt.ItemDataRole.UserRole))
                path.unlink()
                self.refresh_profiles()
                self.message.setText("已删除选中的独立配置；当前使用的设置已保留。")
            except OSError as exc:
                self.message.setText(str(exc))

    def export_profile(self):
        filename, _ = QFileDialog.getSaveFileName(self, "导出歌词配置", "浮光歌词配置.json", "配置文件 (*.json)")
        if filename:
            try:
                Path(filename).write_text(json.dumps({"name": Path(filename).stem, "settings": asdict(self.collect_values())}, ensure_ascii=False, indent=2), "utf-8")
                self.message.setText("当前配置已导出。")
            except OSError as exc:
                self.message.setText(str(exc))

    def import_profile(self):
        filename, _ = QFileDialog.getOpenFileName(self, "导入歌词配置", "", "配置文件 (*.json)")
        if filename:
            try:
                path = Path(filename)
                if path.stat().st_size > 100_000:
                    raise ValueError("配置文件过大")
                data = json.loads(path.read_text("utf-8-sig"))
                values = Settings.from_dict(data.get("settings", data))
                self.apply_requested.emit(values)
                if self.message.text().startswith("无法保存"):
                    return
                self.refresh(values, {})
                self.message.setText("已导入并应用。可以点击“另存为配置”加入配置列表。")
            except (OSError, ValueError, KeyError, AttributeError) as exc:
                self.message.setText("配置导入失败：" + str(exc))

    def choose_color(self, current):
        color = QColorDialog.getColor(QColor(self._color if current else self._normal_color), self,
                                      "选择已播放颜色" if current else "选择未播放颜色")
        if color.isValid():
            if current:
                self._color = color.name()
            else:
                self._normal_color = color.name()
            self._update_color_buttons()
            self.preview()

    def _library_selected(self):
        family = self.font_library.currentData()
        if family:
            self.font.setCurrentFont(QFont(family))

    def _update_color_buttons(self):
        self.highlight_button.setText("已播放 " + self._color.upper())
        self.normal_button.setText("未播放 " + self._normal_color.upper())
        for button, value in ((self.highlight_button, self._color), (self.normal_button, self._normal_color)):
            swatch = QPixmap(32, 32)
            swatch.setDevicePixelRatio(2)
            swatch.fill(Qt.GlobalColor.transparent)
            painter = QPainter(swatch)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor("#B4C4CE"))
            painter.setBrush(QColor(value))
            painter.drawEllipse(2, 2, 12, 12)
            painter.end()
            button.setIcon(QIcon(swatch))

    def collect_values(self):
        values = replace(self.settings,
            font_family=self.font.currentFont().family(), font_size=self.size.value(),
            bold=self.bold.isChecked(), scale=self.scale.value() / 100, line_spacing=self.line_spacing.value() / 100,
            lines=self.lines.value(), opacity=self.opacity.value(),
            alignment=self.alignment.currentData(), color=self._color, normal_color=self._normal_color,
            angle=self.angle.value(), perspective=self.perspective.value(), vertical_perspective=self.vertical_perspective.value(),
            shortcut=self.shortcut.keySequence().toString(QKeySequence.SequenceFormat.PortableText),
            locked=self.locked.isChecked(), offset=self.offset.value(), rtss=self.rtss.isChecked(), rtss_lines=self.rtss_lines.value())
        values.simplified = self.simplified.isChecked()
        values.translation = self.translation.isChecked()
        values.auto_sync = self.auto_sync.isChecked()
        values.frame_rate = self.frame_rate.currentData()
        values.letter_spacing = self.letter_spacing.value()
        values.x = self.x_position.value()
        values.y = self.y_position.value()
        values.height = self.area_height.value()
        return values

    def apply(self):
        values = self.collect_values()
        self.message.clear()
        self.apply_requested.emit(values)

    def _connect_preview(self):
        for spin in (self.size, self.scale, self.line_spacing, self.lines, self.opacity,
                     self.angle, self.perspective, self.vertical_perspective, self.area_height, self.x_position, self.y_position, self.offset, self.rtss_lines, self.letter_spacing):
            spin.valueChanged.connect(self.preview)
        self.font.currentFontChanged.connect(self.preview)
        self.alignment.currentIndexChanged.connect(self.preview)
        self.frame_rate.currentIndexChanged.connect(self.preview)
        for check in (self.bold, self.locked, self.rtss, self.simplified, self.translation, self.auto_sync):
            check.toggled.connect(self.preview)

    def preview(self, *args):
        if not self._updating:
            values = self.collect_values()
            self.preview_canvas.set_settings(values)
            self.preview_requested.emit(values)
            self.message.setText("实时预览中 · 点击应用保存，关闭可恢复上次保存的设置。")

    def reset_perspective(self):
        self.perspective.setValue(0)
        self.vertical_perspective.setValue(0)
        self.angle.setValue(0)

    def set_spatial_view(self, yaw, pitch):
        self.perspective.setValue(yaw)
        self.vertical_perspective.setValue(pitch)

    def reject(self):
        # Escape has the same cancel-preview semantics as the close button.
        self.close_preview()

    def close_preview(self):
        self.preview_finished.emit()
        self.preview_canvas.set_settings(self.settings)
        self.hide()

    def closeEvent(self, event):
        self.preview_finished.emit()
        super().closeEvent(event)

    def _save_close(self):
        self.apply()
        if not self.message.text().startswith("无法保存"):
            self.close_preview()

    def refresh(self, settings, snapshot):
        self._updating = True
        self.settings = settings
        self.size.setValue(settings.font_size)
        self.font.setCurrentFont(QFont(settings.font_family))
        self.bold.setChecked(settings.bold)
        self.scale.setValue(round(settings.scale * 100))
        self.line_spacing.setValue(round(settings.line_spacing * 100))
        self.letter_spacing.setValue(settings.letter_spacing)
        self.area_height.setValue(settings.height)
        self.angle.setValue(settings.angle)
        self.perspective.setValue(settings.perspective)
        self.vertical_perspective.setValue(settings.vertical_perspective)
        self.lines.setValue(settings.lines)
        self.opacity.setValue(settings.opacity)
        self.alignment.setCurrentIndex({"left": 0, "center": 1, "right": 2}.get(settings.alignment, 0))
        self._color, self._normal_color = settings.color, settings.normal_color
        self._update_color_buttons()
        self.x_position.setValue(settings.x)
        self.y_position.setValue(settings.y)
        self.rtss.setChecked(settings.rtss)
        self.rtss_lines.setValue(settings.rtss_lines)
        self.locked.setChecked(settings.locked)
        self.simplified.setChecked(settings.simplified)
        self.translation.setChecked(settings.translation)
        self.auto_sync.setChecked(settings.auto_sync)
        self.frame_rate.setCurrentIndex(max(0, self.frame_rate.findData(settings.frame_rate)))
        self.shortcut.setKeySequence(QKeySequence(settings.shortcut))
        self.offset.setValue(settings.offset)
        self.update_sources(snapshot.get("sources", []))
        self.update_connection(snapshot)
        if not self.query.text() and snapshot.get("title"):
            self.query.setText((snapshot["title"] + " " + snapshot.get("artist", "")).strip())
        self._updating = False
        self.preview_canvas.set_settings(settings)

    def update_sources(self, sources):
        existing = [self.sources.itemData(i) for i in range(1, self.sources.count())]
        if existing == sources:
            return
        selected = self.sources.currentData()
        self.sources.blockSignals(True)
        self.sources.clear()
        self.sources.addItem("自动选择正在播放的播放器", "")
        for source in sources:
            self.sources.addItem(player_name(source), source)
        index = self.sources.findData(selected)
        self.sources.setCurrentIndex(max(0, index))
        self.sources.blockSignals(False)

    def search(self):
        query = self.query.text().strip()
        if not query:
            self.search_status.setText("请先输入歌名或歌手。")
            return
        self._search_serial += 1
        serial = self._search_serial
        self.search_status.setText("正在搜索歌词…")
        self.search_button.setEnabled(False)
        worker = Worker(self.provider.search, query)
        worker.signals.done.connect(lambda results: self._search_done(serial, results))
        worker.signals.failed.connect(lambda message: self._search_failed(serial, message))
        self.pool.start(worker)

    def _search_done(self, serial, results):
        if serial != self._search_serial:
            return
        self.search_button.setEnabled(True)
        self.results.clear()
        for result in results:
            line = f"{result['title']}  ·  {result['artist']}\n{format_time(result.get('duration', 0))}   /   {result['source']}"
            if result.get("synced"):
                line += "   /   同步歌词"
            item = QListWidgetItem(line)
            item.setData(Qt.ItemDataRole.UserRole, result)
            self.results.addItem(item)
        self.search_status.setText(f"找到 {len(results)} 个版本，双击使用。" if results else "没有找到结果，请换一个关键词或导入本地 LRC。")

    def _search_failed(self, serial, message):
        if serial == self._search_serial:
            self.search_button.setEnabled(True)
            self.search_status.setText(message)

    def use_selection(self):
        item = self.results.currentItem()
        if not item:
            self.search_status.setText("请先选中一个歌词版本。")
            return
        self._fetch_serial += 1
        serial = self._fetch_serial
        self.use_button.setEnabled(False)
        self.search_status.setText("正在读取歌词…")
        worker = Worker(self.provider.fetch, item.data(Qt.ItemDataRole.UserRole))
        worker.signals.done.connect(lambda lyrics: self._fetched(serial, lyrics))
        worker.signals.failed.connect(lambda message: self._fetch_failed(serial, message))
        self.pool.start(worker)

    def _fetched(self, serial, lyrics):
        if serial == self._fetch_serial:
            self.use_button.setEnabled(True)
            self.search_status.setText("已使用选中歌词。")
            self.lyric_selected.emit(lyrics)

    def _fetch_failed(self, serial, message):
        if serial == self._fetch_serial:
            self.use_button.setEnabled(True)
            self.search_status.setText(message)

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入歌词", "", "歌词文件 (*.lrc *.txt);;所有文件 (*)")
        if path:
            self.import_requested.emit(path)
