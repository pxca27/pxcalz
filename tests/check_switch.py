"""Verify song identity and timeline arrive together across a real track switch."""
import time
from PySide6.QtWidgets import QApplication
from app.kugou import local_lyrics
from app.media import MediaMonitor


def main():
    app = QApplication([])
    monitor = MediaMonitor()
    states = []
    monitor.snapshot.connect(states.append)
    def until(predicate, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if states and predicate(states[-1]):
                return states[-1]
            time.sleep(.005)
        raise AssertionError(states[-1] if states else "No state")
    original = None
    switched = False
    monitor.start()
    try:
        original = until(lambda s: s.get("source") == "kugou" and s.get("timeline_valid"))
        assert original.get("repeat_label") == "列表循环", "Run in list mode so previous restores the original song"
        at = time.monotonic()
        monitor.command("next")
        changed = until(lambda s: s.get("title") and s["title"] != original["title"] and s.get("timeline_valid"))
        switched = True
        assert changed["position"] < 5, changed
        print(f"Track switch: {original['title']} -> {changed['title']}; identified in {time.monotonic()-at:.3f}s; position {changed['position']:.2f}s", flush=True)
        deadline = time.monotonic() + 3
        lyrics = None
        while time.monotonic() < deadline:
            lyrics = local_lyrics(changed["title"], changed.get("artist", ""))
            if lyrics:
                break
            app.processEvents()
            time.sleep(.05)
        print(f"Local lyrics: {len(lyrics.lines) if lyrics else 0} lines", flush=True)
    finally:
        if original and switched:
            monitor.command("previous")
            until(lambda s: s.get("title") == original["title"] and s.get("timeline_valid"))
            monitor.command("seek", original["position"])
            until(lambda s: abs(s.get("position", 0) - original["position"]) < 1.5)
            if states[-1].get("playing") != original.get("playing"):
                monitor.command("toggle")
                until(lambda s: s.get("playing") == original.get("playing"))
        monitor.stop()
        assert monitor.wait(7500)


if __name__ == "__main__":
    main()
