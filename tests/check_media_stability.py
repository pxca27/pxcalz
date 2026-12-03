"""Stress lyric GC, media-helper recovery and cleanup after parent termination."""
import gc
import multiprocessing
import sys
import time

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication
from app.kugou import parse_krc
from app.kugou_worker import KugouClient
from app.lyrics import Worker
from app.media import MediaMonitor
from app.players import player_kind


def orphan_owner(pipe, source="kugou"):
    client = KugouClient(source)
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if client.read():
                break
            time.sleep(.02)
        assert client.snapshot is not None
        pipe.send(client.process.pid)
        while True:
            client.read()
            time.sleep(.05)
    finally:
        client.close()


def lyric_gc():
    for _ in range(30):
        lines = parse_krc("[1000,2000]<0,1000,0>歌词<1000,1000,0>同步")
        assert lines[0].words
        gc.collect()
    return True


def main():
    import psutil
    app = QApplication([])
    monitor = MediaMonitor()
    snapshots = []
    monitor.snapshot.connect(snapshots.append)
    pool = QThreadPool()
    pool.setMaxThreadCount(3)
    completed = []
    def pump_until(predicate, timeout=12):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if predicate():
                return
            time.sleep(.005)
        raise AssertionError(snapshots[-1] if snapshots else "No snapshots")
    helper = None
    bridge = None
    monitor.start()
    try:
        pump_until(lambda: snapshots and snapshots[-1].get("timeline_valid") and player_kind(snapshots[-1].get("source")))
        source = player_kind(snapshots[-1]["source"])
        bridge = monitor._kugou if source == "kugou" else monitor._bridges[source]
        pump_until(lambda: bridge.snapshot is not None)
        helper = bridge.process
        for _ in range(18):
            worker = Worker(lyric_gc)
            worker.signals.done.connect(completed.append)
            pool.start(worker)
        pump_until(lambda: len(completed) == 18, 25)
        assert all(completed)
        assert "comtypes" not in sys.modules and "pycaw.pycaw" not in sys.modules, "Audio COM objects must stay outside the UI process"
        # Simulate the exact failure class: the native helper disappears. The
        # desktop monitor must remain alive and recreate a working helper.
        helper.terminate()
        helper.join(2)
        def recovered():
            process = bridge.process
            state = bridge.snapshot
            return (process is not None and process is not helper and process.is_alive()
                    and state is not None and state.get("at", 0) >= bridge.started
                    and snapshots[-1].get("timeline_valid"))
        pump_until(recovered)
        assert monitor.isRunning()
        helper = bridge.process
        print(f"Lyric GC stress survived; native helper restarted as PID {helper.pid}.", flush=True)
    finally:
        monitor.stop()
        assert monitor.wait(7500)
        pool.waitForDone(5000)
    assert helper is not None and not helper.is_alive()
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    owner = context.Process(target=orphan_owner, args=(sender, source))
    owner.start()
    try:
        assert receiver.poll(10)
        child_pid = receiver.recv()
        owner.terminate()
        owner.join(3)
        deadline = time.monotonic() + 5
        while psutil.pid_exists(child_pid) and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.02)
        assert not psutil.pid_exists(child_pid), "Media helper remained after its owner exited"
    finally:
        if owner.is_alive():
            owner.terminate()
            owner.join(3)
        receiver.close()
        sender.close()
    print("Media stability passed: cross-thread GC, crash recovery, normal shutdown and orphan prevention.", flush=True)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
