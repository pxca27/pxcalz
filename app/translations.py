"""Attach a player's translation without changing original karaoke timing."""
from bisect import bisect_left
from dataclasses import replace


def attach_translations(lines, translations, tolerance=.75):
    if not lines or not translations:
        return lines
    times = [line.time for line in lines]
    attached = {}
    for translated in translations:
        text = translated.text.strip()
        if not text or text in ('//', '/', '…') or '享有本翻译作品' in text:
            continue
        index = bisect_left(times, translated.time)
        candidates = [i for i in (index - 1, index) if 0 <= i < len(lines)]
        nearest = min(candidates, key=lambda i: abs(times[i] - translated.time))
        if abs(times[nearest] - translated.time) <= tolerance and text != lines[nearest].text.strip():
            bucket = attached.setdefault(nearest, [])
            if text not in bucket:
                bucket.append(text)
    return [replace(line, translation=' / '.join(attached[index])) if index in attached else line
            for index, line in enumerate(lines)]
