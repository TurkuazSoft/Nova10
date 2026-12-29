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
