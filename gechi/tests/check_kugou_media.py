import time
from PySide6.QtWidgets import QApplication
from app.media import MediaMonitor


def main():
    app = QApplication([])
    monitor = MediaMonitor()
    states = []
    monitor.snapshot.connect(states.append)
    monitor.notice.connect(lambda text: print("Notice:", text, flush=True))

    def until(predicate, timeout=12):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if states and predicate(states[-1]):
                return states[-1]
            time.sleep(.04)
        raise AssertionError(states[-1] if states else "No snapshot")

    monitor.command("source", "kugou")
    monitor.start()
    originally_playing = None
    try:
        state = until(lambda s: s.get("source") == "kugou" and s.get("timeline_valid"))
        originally_playing = state["playing"]
        print("Actual timeline:", state["position"], "/", state["duration"], state["timeline_source"], flush=True)
        if not originally_playing:
            monitor.command("toggle")
        playing = until(lambda s: s.get("playing") and s.get("timeline_valid"))
        initial = playing["position"]
        advanced = until(lambda s: s.get("position", 0) > initial + 1)
        print("Playback progressed:", initial, "->", advanced["position"], flush=True)
        monitor.command("toggle")
        until(lambda s: not s.get("playing") and s.get("timeline_valid"))
        print("KuGou end-to-end media passed: automatic detection, actual advancing timeline, pause and resume.", flush=True)
    finally:
        if originally_playing is not None and states and states[-1].get("playing") != originally_playing:
            monitor.command("toggle")
            until(lambda s: s.get("playing") == originally_playing)
        monitor.stop()
        assert monitor.wait(7500)


if __name__ == "__main__":
    main()
