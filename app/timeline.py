"""Keep the playable progress window separate from recording lyric time."""
import time
from .core import is_credit_line, normalize
from .songmatch import title_matches


def prelude_boundary(lyrics):
    """Return the first actual sung line, leaving all credit rows intact."""
    title = normalize(lyrics.title)
    for index, line in enumerate(lyrics.lines):
        text = normalize(line.text)
        header = bool(index == 0 and title and
                      ((text == title and line.time <= 1 and len(lyrics.lines)>1 and is_credit_line(lyrics.lines[1]))
                       or (' - ' in line.text and title_matches(lyrics.title, line.text.split(' - ',1)[0]))))
        if not is_credit_line(line) and not header:
            return (index, line.time) if index > 0 and line.time > 0 else None
    return None


def prelude_scroll(lyrics, seconds):
    boundary = prelude_boundary(lyrics)
    if not boundary:
        return None
    first, cue = boundary
    if seconds > cue:
        return None
    progress = max(0, min(1, seconds / cue))
    eased = progress ** 3 * (10 - 15 * progress + 6 * progress ** 2)
    scroll = first * eased
    # Metadata uses the visual order during the prelude. The first sung
    # line becomes active exactly at its unmodified recording timestamp.
    index = first if seconds >= cue else min(first - 1, max(0, round(scroll)))
    return scroll, index, first


def playback_window(position, start, end):
    start = max(0, float(start))
    duration = max(0, float(end) - start)
    return dict(position=max(0, min(duration, float(position) - start)),
                duration=duration, lyric_offset=start)


def lyric_clock(position, snapshot):
    return position + max(0, snapshot.get("lyric_offset", 0))


def verified_system_position(system_position, native, playing, now):
    """Use the precise system clock only while it agrees with the player."""
    if not native.get('timeline_valid'):
        return system_position
    actual = native.get('position', 0)
    if playing:
        actual += min(1.3, max(0, now - native.get('at', now)))
    return system_position if abs(system_position - actual) <= 1.5 else actual


class SampleClock:
    """Interpolate coarse native samples using the authoritative play state."""
    def __init__(self):
        self.last = None
        self.raw = None
        self.raw_changed_at = 0

    def apply(self, snapshot, now=None):
        now = time.monotonic() if now is None else now
        result = dict(snapshot)
        previous = self.last
        same = previous and all(result.get(key) == previous.get(key) for key in
                                ("source", "title", "artist", "playing", "duration", "lyric_offset"))
        raw = result.get("position", 0)
        target = raw
        if result.get("playing"):
            # The helper stamps its sample before passing it to the monitor.
            # Only use observed transport age, never a guessed audio offset.
            target += min(.25, max(0, now - result.get("at", now)))
        if not same or raw != self.raw:
            self.raw_changed_at = now
        if same and result.get("playing") and result.get("timeline_valid"):
            elapsed = max(0, now - previous["at"])
            predicted = previous["position"] + elapsed * result.get("rate", 1)
            # Small corrections belong to the quantized native clock. Spread
            # them across frames; a real seek must move immediately instead.
            error = target - predicted
            if abs(error) <= 1.5 and now - self.raw_changed_at < 1.5:
                correction = max(-elapsed * .25, min(elapsed * .25, error)) if raw != self.raw else 0
                result["position"] = min(result.get("duration") or float("inf"), predicted + correction)
            elif raw == self.raw:
                result["position"] = previous["position"]
        self.raw = raw
        result["sync_adjustment"] = result.get("position", 0) - raw
        result["at"] = now
        self.last = dict(result)
        return result
