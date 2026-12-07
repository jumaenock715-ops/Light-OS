# SPDX-License-Identifier: Apache-2.0
import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"desktop"/"light-shell"))
from light_alerts import AlertAudio,AlertNotification,NotificationAlertPolicy
class Settings:
    do_not_disturb=False; notification_sounds=True; critical_bypass_dnd=True
    def app_notification_prefs(self,key): return {"banner":True,"sound":True}
def note(urgency=1,**kw):
    values=dict(id=1,app_name="Mail",app_icon="",summary="Hello",body="",actions=[],urgency=urgency,
                expire_timeout=-1,app_key="mail")
    values.update(kw); return AlertNotification(**values)
class AlertPolicyTests(unittest.TestCase):
    def test_normal(self): self.assertEqual(NotificationAlertPolicy(Settings()).decide(note()),(True,True))
    def test_dnd_suppresses_and_critical_bypasses(self):
        s=Settings(); s.do_not_disturb=True; p=NotificationAlertPolicy(s)
        self.assertEqual(p.decide(note()),(False,False)); self.assertEqual(p.decide(note(2)),(True,True))
    def test_critical_bypass_can_be_disabled(self):
        s=Settings(); s.do_not_disturb=True; s.critical_bypass_dnd=False
        self.assertEqual(NotificationAlertPolicy(s).decide(note(2)),(False,False))
    def test_app_and_global_sound_preferences(self):
        s=Settings(); s.app_notification_prefs=lambda _k:{"banner":False,"sound":True}
        self.assertEqual(NotificationAlertPolicy(s).decide(note()),(False,True))
        s.notification_sounds=False
        self.assertEqual(NotificationAlertPolicy(s).decide(note()),(False,False))
    def test_sound_name_cannot_escape_sound_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); sounds=root/"sounds"; sounds.mkdir(); (sounds/"message.oga").write_bytes(b"")
            audio=AlertAudio(str(sounds),player="not-installed")
            self.assertEqual(audio.resolve(note()),str(sounds/"message.oga"))
            self.assertIsNone(audio.resolve(note(sound_name="../../etc/passwd")))
if __name__=="__main__": unittest.main()
