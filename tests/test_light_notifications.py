# SPDX-License-Identifier: Apache-2.0
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop" / "light-shell"))
from light_notifications import NotificationCenter


class NotificationCenterTests(unittest.TestCase):
    def setUp(self):
        self.center = NotificationCenter(limit=3)
        self.events = []
        self.center.subscribe(lambda: self.events.append(len(self.center.records)))

    def notify(self, app="Mail", summary="New message", replace=0):
        return self.center.notify(app, replace, "", summary, "Hello", [], {}, -1)

    def test_grouping(self):
        self.notify(); self.notify(summary="Second"); self.notify("Calendar", "Meeting")
        self.assertEqual([len(x) for x in self.center.grouped().values()], [1, 2])

    def test_replace(self):
        first = self.notify()
        self.assertEqual(self.notify(summary="Updated", replace=first), first)
        self.assertEqual(self.center.records[first]["summary"], "Updated")
        self.assertEqual(len(self.center.records), 1)

    def test_dismiss_and_clear(self):
        first = self.notify()
        self.assertTrue(self.center.close(first))
        self.assertFalse(self.center.close(first))
        self.notify(); self.notify("Calendar")
        self.assertEqual(len(self.center.clear()), 2)
        self.assertFalse(self.center.records)

    def test_history_limit(self):
        ids = [self.notify(summary=str(i)) for i in range(5)]
        self.assertEqual(len(self.center.records), 3)
        self.assertNotIn(ids[0], self.center.records)

    def test_listeners(self):
        self.notify()
        self.center.close(999)
        self.assertEqual(self.events, [1])


if __name__ == "__main__":
    unittest.main()
