"""Fetch real online words and recover deliberately renamed native lyric files."""
from pathlib import Path
import json
import shutil
import tempfile
import time
from unittest.mock import patch
from app.lyrics import LyricProvider
from app.players import qq_cache_files


def main():
    output = Path(__file__).resolve().parents[1] / 'build/online-cache-regression.json'
    results = []
    cases = [('且问', '阿悠悠'), ('Burning', 'Maria Arredondo'),
             ('The Day You Went Away', 'M2M'),
             ('和宇宙的温柔关联 (Live合唱版片段)', '房东的猫')]
    for title, artist in cases:
        at = time.monotonic()
        row = dict(title=title, artist=artist)
        try:
            candidates = qq_cache_files(title, artist)
            if not candidates:
                raise RuntimeError('No original local fixture for this recording')
            original = candidates[0][0]
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                renamed = root / '7d2189a0-opaque-cache.qrc'
                shutil.copy2(original, renamed)
                provider = LyricProvider(root / 'saved')
                with patch('app.qqlyrics.qq_lyric_directories', return_value=[root]):
                    # Call the online-content path directly to prove it does
                    # not depend on direct filename/tag lookup succeeding.
                    lyrics = provider._lookup_cache_by_online_text(title, artist, 'Tencent.QQMusic')
                if not lyrics:
                    raise RuntimeError('Online words did not locate the renamed cache')
                row.update(passed=True, source=lyrics.source, lines=len(lyrics.lines),
                           first_timestamp=lyrics.lines[0].time,
                           native_clock_retained=lyrics.source == 'QQ本地 QRC')
        except Exception as exc:
            row.update(passed=False, error=str(exc))
        row['seconds'] = round(time.monotonic() - at, 3)
        results.append(row)
        output.write_text(json.dumps(results, ensure_ascii=False, indent=2), 'utf-8')
        print(json.dumps(row, ensure_ascii=False), flush=True)
    print('Online/cache TOTAL', len(results), 'PASSED', sum(row['passed'] for row in results), flush=True)


if __name__ == '__main__':
    main()
