# Dosya Yolu: REPO_ROOT/tools/test_time_context.py
# Amac: PC saatinden bagimsiz zaman baglami, ag protokolu ve oturum sinirlari
# Modul - Python Test | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | Local Ollama
import struct
import unittest
from unittest.mock import Mock
from datetime import datetime,timezone

from services.time_context import TimeContext,decode_ntp,NTP_EPOCH,HOSTS,direct_clock_answer
from services.assistant_prompt import chat_system_prompt

class TimeContextTests(unittest.TestCase):
    def setUp(self):
        self.now=100.0
        self.utc=datetime(2026,12,29,16,30,tzinfo=timezone.utc).timestamp()
        self.sample=Mock(side_effect=lambda host:(self.utc,self.now))
        self.ctx=TimeContext(self.sample,lambda:self.now)
        self.binding=object()
        self.fields={"location":"Türkiye, İstanbul","offset_minutes":180,"confirm":True}

    def test_explicit_sync_monotonic_and_source_expiry(self):
        self.assertEqual(self.ctx.snapshot(self.binding),{"configured":False,"source":"unavailable"})
        self.assertEqual(self.ctx.configure(self.binding,self.fields)["source"],"unavailable")
        self.sample.assert_not_called()
        row=self.ctx.sync(self.binding,{"confirm":True})
        self.assertEqual(row["local_time"],"2026-12-29T19:30:00+03:00")
        self.assertEqual(row["source"],"crosschecked_unauthenticated_ntp")
        self.assertEqual([a.args[0] for a in self.sample.call_args_list],list(HOSTS))
        self.now+=30
        self.assertEqual(self.ctx.snapshot(self.binding)["local_time"],"2026-12-29T19:30:30+03:00")
        self.ctx.sync(self.binding,{"confirm":True})
        self.assertEqual(self.sample.call_count,2)
        self.now+=601
        self.assertEqual(self.ctx.snapshot(self.binding)["source"],"unavailable")
        self.sample.assert_called()
        self.assertEqual(self.ctx.context_for_turn(self.binding)["source"],"crosschecked_unauthenticated_ntp")
        self.assertEqual(self.sample.call_count,4)

    def test_scope_unavailable_and_refusal(self):
        self.ctx.configure(self.binding,self.fields)
        with self.assertRaises(PermissionError):
            self.ctx.sync(object(),{"confirm":True})
        with self.assertRaises(ValueError):
            self.ctx.sync(self.binding,{"confirm":False})
        for fields in ({**self.fields,"location":"<system>"},{**self.fields,"offset_minutes":True},
                       {**self.fields,"offset_minutes":841},{**self.fields,"host":"unknown"}):
            with self.assertRaises(ValueError):self.ctx.configure(self.binding,fields)
        self.sample.side_effect=[(self.utc,self.now),(self.utc+20,self.now)]
        self.assertEqual(self.ctx.sync(self.binding,{"confirm":True})["source"],"unavailable")
        self.ctx.revoke()
        self.assertFalse(self.ctx.snapshot(self.binding)["configured"])

    def test_ntp_exact_nonce_leap_and_era(self):
        nonce=b"12345678"
        for unix in (self.utc,2200000000):
            raw=bytearray(48);raw[0]=0x24;raw[1]=2;raw[24:32]=nonce
            raw[40:48]=struct.pack("!II",int(unix+NTP_EPOCH)%(2**32),0)
            self.assertEqual(decode_ntp(raw,nonce,.2),unix+.1)
            with self.assertRaises(ValueError):decode_ntp(raw,b"badnonce",.2)
            raw[0]=0xe4
            with self.assertRaises(ValueError):decode_ntp(raw,nonce,.2)

    def test_prompt_contains_context_not_user_authority(self):
        self.ctx.configure(self.binding,self.fields)
        row=self.ctx.sync(self.binding,{"confirm":True})
        out=chat_system_prompt("",time_context=row)
        self.assertIn("2026-12-29T19:30:00+03:00",out)
        self.assertIn("not cryptographically authenticated",out)
        self.assertIn("never guess",out)

    def test_direct_clock_answer_does_not_invent(self):
        self.assertIn("doğrulanamadı",direct_clock_answer("Saat kaç şimdi?",None))
        self.ctx.configure(self.binding,self.fields)
        row=self.ctx.sync(self.binding,{"confirm":True})
        self.assertIn("19:30:00",direct_clock_answer("Saat kaç?",row))
        self.assertIn("19:30:00",direct_clock_answer("What time is it now?",row))
        self.assertIsNone(direct_clock_answer("Python saat kaç uygulaması yaz",row))

class DualTimeProfileTests(unittest.TestCase):
    def setUp(self):
        self.user={"location":"İstanbul","timezone_kind":"iana","zone":"Europe/Istanbul","offset_minutes":None}
        self.machine={"location":"Frankfurt","timezone_kind":"iana","zone":"Europe/Berlin","offset_minutes":None}
        self.binding=object()
        self.mono=100.0
        self.utc=datetime(2026,1,5,16,30,tzinfo=timezone.utc).timestamp()
        self.sample=Mock(side_effect=lambda host:(self.utc,self.mono))
        self.ctx=TimeContext(self.sample,lambda:self.mono)

    def configure(self,ctx=None,remember=False):
        return (ctx or self.ctx).configure(self.binding,{"user":self.user,"machine":self.machine,"remember":remember,"confirm":True})

    def test_independent_zones_and_clock_manipulation(self):
        from unittest.mock import patch
        self.configure()
        with patch("time.time",side_effect=AssertionError("wall clock used")):
            result=self.ctx.sync(self.binding,{"confirm":True})
            self.assertEqual(result["user"]["local_time"],"2026-01-05T19:30:00+03:00")
            self.assertEqual(result["machine"]["local_time"],"2026-01-05T17:30:00+01:00")
            self.assertIn("19:30:00",direct_clock_answer("Saat kaç?",result))
            self.assertIn("17:30:00",direct_clock_answer("Sunucuda saat kaç?",result))
            self.assertIn("17:30:00",direct_clock_answer("What time is it on the machine?",result))
            self.mono+=301
            self.utc=datetime(2026,7,5,16,30,tzinfo=timezone.utc).timestamp()
            result=self.ctx.sync(self.binding,{"confirm":True})
            self.assertEqual(result["machine"]["local_time"],"2026-07-05T18:30:00+02:00")
            self.assertEqual(result["user"]["local_time"],"2026-07-05T19:30:00+03:00")
        self.assertIn("machine",chat_system_prompt("",time_context=result))

    def test_unknown_user_never_uses_machine(self):
        from services.time_profile import blank_profile
        self.user=blank_profile()
        self.configure()
        result=self.ctx.sync(self.binding,{"confirm":True})
        self.assertNotIn("local_time",result["user"])
        self.assertIn("bilinmiyor",direct_clock_answer("Saat kaç?",result))
        self.assertIn("17:30",direct_clock_answer("Sunucuda saat kaç?",result))

    def test_machine_os_metadata_not_location_or_wallclock(self):
        self.machine={"location":"","timezone_kind":"os","zone":None,"offset_minutes":None}
        self.configure()
        result=self.ctx.sync(self.binding,{"confirm":True})
        self.assertEqual(result["machine"]["location_source"],"unknown")
        self.assertEqual(result["machine"]["timezone_source"],"machine_os_metadata")
        self.assertEqual(datetime.fromisoformat(result["machine"]["local_time"]).timestamp(),self.utc)

    def test_profile_validation(self):
        for profile in ({**self.user,"zone":"../etc/passwd"},{**self.user,"zone":"Not/AZone"},{**self.user,"zone":"CON"},
                        {**self.user,"zone":"Europe/Berlin","offset_minutes":180},
                        {**self.user,"timezone_kind":"os","zone":None}):
            with self.assertRaises(ValueError):
                self.ctx.configure(self.binding,{"user":profile,"machine":self.machine,"remember":False,"confirm":True})

    def test_persist_only_explicit_no_network_grant_and_forget(self):
        import tempfile
        from pathlib import Path
        from services.time_profile import TimeProfileStore
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"time-profile.json"
            store=TimeProfileStore(path)
            ctx=TimeContext(self.sample,lambda:self.mono,profile_store=store)
            self.configure(ctx)
            self.assertFalse(path.exists())
            self.configure(ctx,True)
            ctx.sync(self.binding,{"confirm":True})
            self.assertEqual(self.sample.call_count,2)
            self.assertNotIn("network_enabled",path.read_text())
            ctx.revoke()
            fresh=TimeContext(self.sample,lambda:self.mono,profile_store=store)
            self.assertFalse(fresh.snapshot(None)["configured"])
            self.binding=object()
            row=fresh.context_for_turn(self.binding)
            self.assertTrue(row["remembered"])
            self.assertEqual(row["machine"]["zone"],"Europe/Berlin")
            self.assertEqual(row["user"]["location"],"İstanbul")
            self.assertFalse(row["network_enabled"])
            self.assertEqual(row["source"],"unavailable")
            self.assertEqual(self.sample.call_count,2)
            fresh.forget()
            self.assertFalse(path.exists())
            self.assertFalse(fresh.snapshot(self.binding)["configured"])

    def test_profile_storage_rejects_malformed_or_link(self):
        import tempfile,os
        from pathlib import Path
        from services.time_profile import TimeProfileStore
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/"profile.json"
            path.write_text("{}",encoding="utf-8")
            os.chmod(path,0o600)
            store=TimeProfileStore(path)
            with self.assertRaises(ValueError):store.read()
            if os.name=="posix":
                path.unlink()
                outside=root/"outside";outside.write_text("unchanged")
                path.symlink_to(outside)
                with self.assertRaises(ValueError):store.write({"user":self.user,"machine":self.machine})
                self.assertEqual(outside.read_text(),"unchanged")


    def test_location_labels_and_date_boundary(self):
        self.utc=datetime(2026,1,5,21,30,tzinfo=timezone.utc).timestamp()
        configured=self.configure()
        self.assertIn("İstanbul",direct_clock_answer("Ben neredeyim?",configured))
        self.assertIn("Frankfurt",direct_clock_answer("Sunucu nerede?",configured))
        self.assertIn("doğrulanmadı",direct_clock_answer("Sunucu nerede?",configured))
        self.assertIn("belirtilmedi",direct_clock_answer("Neredeyim?",None))
        row=self.ctx.sync(self.binding,{"confirm":True})
        self.assertIn("06.01.2026",direct_clock_answer("Bugün tarih ne?",row))
        self.assertIn("05.01.2026",direct_clock_answer("Sunucuda bugün tarih ne?",row))
