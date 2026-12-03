"""Keep third-party accessibility providers outside the media/UI process."""
import multiprocessing
import logging
import queue
import time

log = logging.getLogger(__name__)


def bridge_worker(commands, results, source="kugou"):
    import sys
    import gc
    import os
    import threading
    from .core import DATA_DIR
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=DATA_DIR / ("media-" + source + ".log"),
                        level=logging.WARNING, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.coinit_flags = 0
    # COM cycles must be collected by their owning thread, never the Queue
    # feeder thread. The main UI process never imports these COM interfaces.
    gc.disable()
    parent = multiprocessing.parent_process()
    finished = threading.Event()
    def watch_parent():
        while not finished.wait(.5):
            if parent is not None and not parent.is_alive():
                os._exit(0)
    threading.Thread(target=watch_parent, daemon=True).start()
    import comtypes
    from .kugou import KugouBridge
    from .audio import AudioPeak
    if source == "kugou":
        bridge = KugouBridge()
    else:
        from .desktop_player import DesktopPlayerBridge
        bridge = DesktopPlayerBridge(source)
    audio = AudioPeak()
    collect_at = time.monotonic() + 2
    def publish(kind, value):
        try:
            results.put_nowait((kind, value))
        except queue.Full:
            pass
    try:
        while parent is None or parent.is_alive():
            try:
                action, value = commands.get(timeout=.05)
                if action in ("seek", "volume"):
                    while True:
                        try:
                            following_action, following_value = commands.get_nowait()
                            if following_action == action:
                                value = following_value
                            else:
                                commands.put((following_action, following_value))
                                break
                        except queue.Empty:
                            break
                if action == "stop":
                    return
                try:
                    result = bridge.command(action, value)
                    publish("command", (action, result))
                except Exception:
                    log.warning('%s command %s failed', source, action, exc_info=True)
                    publish("command", (action, False))
            except queue.Empty:
                pass
            publish("snapshot", bridge.read())
            publish("audible", audio.read())
            if time.monotonic() >= collect_at:
                gc.collect()
                collect_at = time.monotonic() + 2
    finally:
        finished.set()
        audio.close()
        bridge = None
        gc.collect()
        results.cancel_join_thread()
        comtypes.CoUninitialize()


class KugouClient:
    def __init__(self, source="kugou"):
        self.source = source
        self.process = None
        self.commands = None
        self.results = None
        self.snapshot = None
        self.last_received = 0
        self.started = 0
        self.command_results = []
        self.audible = False

    def _start(self):
        context = multiprocessing.get_context("spawn")
        self.commands, self.results = context.Queue(16), context.Queue(32)
        self.process = context.Process(target=bridge_worker, args=(self.commands, self.results, self.source), daemon=True)
        self.process.start()
        self.started = time.monotonic()
        self.last_received = self.started

    def read(self):
        if self.process is None:
            self._start()
        now = time.monotonic()
        if not self.process.is_alive() or now - self.last_received > 20:
            log.warning("Restarting media helper (exit code %s)", self.process.exitcode)
            self.close()
            self._start()
            return None
        while True:
            try:
                kind, result = self.results.get_nowait()
                self.last_received = now
                if kind == "snapshot":
                    self.snapshot = result
                elif kind == "audible":
                    self.audible = result
                else:
                    self.command_results.append(result)
            except queue.Empty:
                break
        if self.snapshot and now - self.snapshot["at"] < 2:
            return dict(self.snapshot)
        return None

    def command(self, action, value=None):
        if not self.process or not self.process.is_alive():
            return False
        try:
            self.commands.put_nowait((action, value))
            return True
        except queue.Full:
            return False

    def close(self):
        if self.process:
            if self.process.is_alive():
                self.process.terminate()
            self.process.join(timeout=.6)
        for channel in (self.commands, self.results):
            if channel:
                channel.cancel_join_thread()
                channel.close()
        self.process = None
        self.snapshot = None
        self.audible = False
