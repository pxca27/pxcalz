import gc
import time
import unittest

from PySide6.QtCore import QCoreApplication, QThreadPool
from shiboken6 import delete
from app.lyrics import Worker


class FastWorkerTests(unittest.TestCase):
    def test_late_result_after_qt_teardown_does_not_emit_or_raise(self):
        app = QCoreApplication.instance() or QCoreApplication([])
        for fail in (False, True):
            def complete_after_teardown():
                delete(worker.signals)
                if fail:
                    raise ValueError("Request failed after UI teardown")
                return "late result"
            worker = Worker(complete_after_teardown)
            results = []
            worker.signals.done.connect(results.append)
            if fail:
                with self.assertLogs("app.lyrics", level="ERROR"):
                    worker.run()
            else:
                worker.run()
            self.assertEqual(results, [])
            self.assertNotIn(worker, Worker.active)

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
