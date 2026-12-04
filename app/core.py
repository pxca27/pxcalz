from __future__ import annotations

import bisect
import hashlib
import json
import math
import os
import sys
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

def data_directory():
    if getattr(sys, "frozen", False):
        directory = Path(sys.executable).resolve().parent
        if (directory / "portable.flag").exists():
            return directory / "用户配置"
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "FloatingLyrics"


DATA_DIR = data_directory()


@dataclass
class Settings:
    x: int = 48
    y: int = 220
    width: int = 510
    height: int = 430
    font_family: str = "Microsoft YaHei UI"
    font_size: int = 25
    bold: bool = False
    scale: float = 1.0
    line_spacing: float = 1.85
    letter_spacing: float = 0.0
    lines: int = 7
    opacity: int = 95
    color: str = "#81F4D0"
    normal_color: str = "#FFFFFF"
    alignment: str = "left"
    angle: float = 0.0
    perspective: int = 18
    vertical_perspective: int = 0
    simplified: bool = True
    translation: bool = True
    auto_sync: bool = True
    frame_rate: int = 0
    locked: bool = False
    shortcut: str = "Ctrl+Alt+L"
    offset: float = 0.0
    rtss: bool = False
    rtss_lines: int = 3

    @classmethod
    def load(cls, path: Path | None = None):
        try:
            values = json.loads((path or DATA_DIR / "settings.json").read_text("utf-8"))
            return cls.from_dict(values)
        except (OSError, ValueError, TypeError):
            return cls()

    @classmethod
    def from_dict(cls, values):
        if not isinstance(values, dict):
            raise ValueError("配置内容必须为 JSON 对象")
        defaults = cls()
        values = dict(values)
        # Correct the old preview's automatically applied -4° rotation.
        if "perspective" not in values and values.get("angle") == -4:
            values["angle"] = 0
        for key, value in values.items():
            if key not in cls.__dataclass_fields__:
                continue
            default = getattr(defaults, key)
            if isinstance(default, bool):
                valid = type(value) is bool
            elif isinstance(default, (int, float)):
                valid = type(value) in (int, float) and math.isfinite(value)
            else:
                valid = isinstance(value, str) and len(value) < 300
            if not valid:
                raise ValueError(f"配置字段 {key} 格式无效")
        try:
            s = cls(**{k: v for k, v in values.items() if k in cls.__dataclass_fields__})
            s.x, s.y = max(-32768, min(32767, int(s.x))), max(-32768, min(32767, int(s.y)))
            s.width = max(350, min(1600, int(s.width)))
            s.height = max(210, min(1600, int(s.height)))
            s.font_size = max(14, min(64, int(s.font_size)))
            s.lines = max(1, min(11, int(s.lines)))
            s.opacity = max(0, min(100, int(s.opacity)))
            s.offset = max(-300, min(300, float(s.offset)))
            s.angle = max(-360, min(360, float(s.angle)))
            s.perspective = max(-90, min(90, int(math.remainder(s.perspective, 360))))
            s.vertical_perspective = max(-90, min(90, int(math.remainder(s.vertical_perspective, 360))))
            s.letter_spacing = max(0, min(12, float(s.letter_spacing)))
            s.scale = max(.25, min(3, float(s.scale)))
            s.line_spacing = max(1.1, min(3, float(s.line_spacing)))
            s.rtss_lines = max(1, min(5, int(s.rtss_lines)))
            if s.frame_rate not in (0, 30, 60, 90, 120, 144, 165, 180, 240):
                s.frame_rate = 0
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", s.color) or not re.fullmatch(r"#[0-9a-fA-F]{6}", s.normal_color):
                raise ValueError("颜色配置无效")
            return s
        except (ValueError, TypeError) as exc:
            raise ValueError("配置格式无效：" + str(exc)) from exc

    def save(self, path: Path | None = None):
        path = path or DATA_DIR / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), "utf-8")
        temporary.replace(path)


@dataclass
class LyricWord:
    offset: float
    duration: float
    text: str


@dataclass
class LyricLine:
    time: float
    text: str
    duration: float = 0
    words: list[LyricWord] = field(default_factory=list)
    translation: str = ""

    def sung_characters(self, seconds: float, end: float) -> float:
        """Preserve KRC syllable timing; ordinary LRC interpolates within a line."""
        elapsed = seconds - self.time
        if elapsed <= 0:
            return 0.0
        if self.words:
            count = 0.0
            for word in self.words:
                fraction = max(0, min(1, (elapsed - word.offset) / word.duration)) if word.duration > 0 else float(elapsed >= word.offset)
                count += len(word.text) * fraction
            return min(len(self.text), count)
        duration = self.duration or max(.1, end - self.time)
        return len(self.text) * max(0, min(1, elapsed / duration))


def group_repeated_phrases(lines):
    """Keep two adjacent short repetitions in one visual lyric unit."""
    result = []
    index = 0
    while index < len(lines):
        first = lines[index]
        if index + 1 < len(lines):
            second = lines[index + 1]
            phrase = normalize(first.text)
            gap = second.time - first.time
            if (1 < len(phrase) <= 6 and phrase == normalize(second.text)
                    and .05 <= gap <= 3 and not is_credit_line(first)
                    and first.text.strip() == second.text.strip()):
                first_words = list(first.words) or [LyricWord(0, first.duration or gap, first.text)]
                second_duration = second.duration or (lines[index + 2].time - second.time if index + 2 < len(lines) else gap)
                second_words = list(second.words) or [LyricWord(0, max(.1,second_duration), second.text)]
                words = first_words + [LyricWord(gap,0,' ')] + [LyricWord(gap + word.offset,word.duration,word.text) for word in second_words]
                translation = ' '.join(text for text in (first.translation,second.translation) if text)
                result.append(LyricLine(first.time,first.text + ' ' + second.text,
                                       max(first.duration,gap + max(.1,second_duration)),words,translation))
                index += 2
                continue
        result.append(first)
        index += 1
    return result


@dataclass
class Lyrics:
    title: str = ""
    artist: str = ""
    lines: list[LyricLine] = field(default_factory=list)
    plain: str = ""
    source: str = ""
    instrumental: bool = False
    revision: str = ""

    def __post_init__(self):
        self.lines = group_repeated_phrases(self.lines)

    def index_at(self, seconds: float):
        return bisect.bisect_right([line.time for line in self.lines], seconds) - 1

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        value = dict(value)
        lines = []
        for item in value.get("lines", []):
            item = dict(item)
            item["words"] = [LyricWord(**word) for word in item.get("words", [])]
            lines.append(LyricLine(**item))
        value["lines"] = lines
        return cls(**value)


def is_credit_line(line):
    """Identify introductory production text without removing it."""
    credits = re.compile(r'^(?:作?词(?:Lyrics)?|作?曲(?:Music)?|编曲(?:Arranger)?|制作人(?:Produced\s*by)?|制作|录音(?:工作室)?|混音(?:/母带工作室)?|母带(?:工作室)?|发行|出品人?|监制|吉他|贝斯|鼓|笛子|古筝|弦乐|和声(?:编写)?|音频编辑|原唱|演唱|企划|统筹|宣传|推广|营销|封面|视觉设计|OP(?:/SP)?|SP|Lyrics|Composer|Arranger|Produced\s*by)\s*[:：]', re.I)
    return bool(credits.match(line.text.strip()) or (('著作权人' in line.text or '著作人' in line.text) and '许可' in line.text)
                or re.match(r'^(?:Arranged|Produced|Written|Composed)\s+by\b',line.text.strip(),re.I)
                or re.search(r'企划.*专辑|专辑[「《]|本(?:歌曲|作品).*由.*(?:发行|出品)',line.text))


def parse_lrc(text: str) -> list[LyricLine]:
    """Accept repeated timestamps, translations, variable precision and LRC offsets."""
    offset_match = re.search(r"\[offset\s*:\s*([+-]?\d+)\]", text, re.I)
    offset = int(offset_match.group(1)) / 1000 if offset_match else 0
    stamp = re.compile(r"\[(\d+):(\d{1,2})(?:[.:](\d{1,3}))?\]")
    grouped: dict[float, list[str]] = {}
    for raw in text.lstrip("\ufeff").splitlines():
        times = list(stamp.finditer(raw))
        if not times:
            continue
        line = stamp.sub("", raw).strip()
        line = re.sub(r"<\d+:\d+(?:\.\d+)?>", "", line)
        if not line:
            continue
        for match in times:
            if int(match[2]) >= 60:
                continue
            seconds = int(match[1]) * 60 + int(match[2]) + float("0." + (match[3] or "0")) + offset
            bucket = grouped.setdefault(round(seconds, 4), [])
            if line not in bucket:
                bucket.append(line)
    return [LyricLine(t, " / ".join(parts)) for t, parts in sorted(grouped.items())]


def identity(title: str, artist: str, duration: float = 0):
    raw = f"{title.strip().casefold()}\0{artist.strip().casefold()}\0{round(duration)}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def normalize(text: str):
    return re.sub(r"[^\w]", "", text.casefold(), flags=re.UNICODE)


def format_time(seconds: float):
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
