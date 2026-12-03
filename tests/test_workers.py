import gc
import time
import unittest

from PySide6.QtCore import QCoreApplication, QThreadPool
from app.lyrics import Worker


class FastWorkerTests(unittest.TestCase):
    def test_immediate_local_results_survive_until_ui_delivery(self):
        app = QCoreApplication.instance() or QCoreApplication([])
        pool = QThreadPool()
        results = []
        for index in range(20):
            worker = Worker(lambda value: value, index)
            worker.signals.done.connect(results.append)
            pool.start(worker)
        del worker
        pool.waitForDone(2000)
        gc.collect()
        deadline = time.monotonic() + 2
        while len(results) < 20 and time.monotonic() < deadline:
            app.processEvents()
        app.processEvents()
        self.assertEqual(sorted(results), list(range(20)))
        self.assertEqual(len(Worker.active), 0)
