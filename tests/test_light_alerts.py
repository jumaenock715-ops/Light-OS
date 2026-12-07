# SPDX-License-Identifier: Apache-2.0
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop" / "light-shell"))
from light_alerts import AlertNotification, NotificationAlertPolicy


class Settings:
    do_not_disturb = False
    critical_bypass_dnd = True
    notification_sounds = True

    def __init__(self):
        self.preferences = {}

    def app_notification_prefs(self, app_key):
        return {"banner": True, "sound": True, **self.preferences.get(app_key, {})}


def make_notification(urgency=1, **overrides):
    values = dict(id=1, app_name="Mail", app_icon="", summary="Message", body="Hello",
                  actions=[], urgency=urgency, expire_timeout=-1, app_key="mail")
    values.update(overrides)
    return AlertNotification(**values)


class NotificationAlertPolicyTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.policy = NotificationAlertPolicy(self.settings)

    def test_normal_alert_has_banner_and_sound(self):
        self.assertEqual(self.policy.decide(make_notification()), (True, True))

    def test_low_urgency_has_no_sound(self):
        self.assertEqual(self.policy.decide(make_notification(urgency=0)), (True, False))

    def test_dnd_suppresses_normal_banner_and_sound(self):
        self.settings.do_not_disturb = True
        self.assertEqual(self.policy.decide(make_notification()), (False, False))

    def test_critical_alert_bypasses_dnd_by_default(self):
        self.settings.do_not_disturb = True
        self.assertEqual(self.policy.decide(make_notification(urgency=2)), (True, True))

    def test_critical_bypass_can_be_disabled(self):
        self.settings.do_not_disturb = True
        self.settings.critical_bypass_dnd = False
        self.assertEqual(self.policy.decide(make_notification(urgency=2)), (False, False))

    def test_per_app_banner_and_sound_preferences(self):
        self.settings.preferences["mail"] = {"banner": False, "sound": False}
        self.assertEqual(self.policy.decide(make_notification()), (False, False))

    def test_suppress_sound_hint_and_global_setting(self):
        self.assertEqual(self.policy.decide(make_notification(suppress_sound=True)), (True, False))
        self.settings.notification_sounds = False
        self.assertEqual(self.policy.decide(make_notification()), (True, False))


if __name__ == "__main__":
    unittest.main()
