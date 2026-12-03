"""Verify KuGou timeline, repeat modes and application volume; restore values."""
import time
from app.kugou import local_lyrics
from app.kugou_worker import KugouClient


def wait_for(client, predicate, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.read()
        if state and predicate(state):
            return state
        time.sleep(.1)
    raise AssertionError("KuGou state unavailable or control not accepted")


def main():
    client = KugouClient()
    try:
        state = wait_for(client, lambda state: state["duration"] > 0)
        print("Direct KuGou state:", state, flush=True)
        before = state["position"]
        target = min(state["duration"] - 1, before + 3)
        try:
            assert client.command("seek", target)
            wait_for(client, lambda state: abs(state["position"] - target) < 1)
        finally:
            client.command("seek", before)
            wait_for(client, lambda state: abs(state["position"] - before) < 1)
        old_repeat = state["repeat_label"]
        try:
            client.command("repeat", "列表循环")
            wait_for(client, lambda state: state["repeat_label"] == "列表循环")
            for label in ("随机播放", "单曲循环", "列表循环"):
                assert client.command("repeat")
                wait_for(client, lambda state: state["repeat_label"] == label)
        finally:
            client.command("repeat", old_repeat)
            wait_for(client, lambda state: state["repeat_label"] == old_repeat)
        old_volume = state["volume"]
        try:
            target = 80 if old_volume != 80 else 70
            assert client.command("volume", target)
            wait_for(client, lambda state: abs(state["volume"] - target) <= 1)
        finally:
            client.command("volume", old_volume)
            wait_for(client, lambda state: abs(state["volume"] - old_volume) <= 1)
        print("KuGou integration passed: timeline, seek, list/shuffle/single cycle and volume; original state restored.", flush=True)
    finally:
        client.close()


if __name__ == "__main__":
    main()
