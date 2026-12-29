# Dosya Yolu: REPO_ROOT/tools/test_signed_time_context.py
# Amac: Urun imzali zaman oturum izni, kaynak ve iptal regresyonu
# Modul - Python Test | Version: 0.1.0
# Bagimli Oldugu Katman: Workspace | RFC10049

from datetime import datetime, timezone
from threading import Event
import subprocess
import unittest
from unittest.mock import Mock, patch

from services.assistant_prompt import chat_system_prompt
from services.roughtime_chain import Assertion, Measurement, MeasurementError, DeliveryUnavailable
from services.roughtime_transport import CHAIN_SOURCES, _child_exchange, measure_signed_time
from services.roughtime_wire import SignedSample, make_request
from services.signed_time_session import SIGNED_SOURCE
from services.time_context import TimeContext, direct_clock_answer


class SignedTimeContextTests(unittest.TestCase):
    def setUp(self):
        self.binding=object()
        self.mono=100.0
        self.utc=int(datetime(2026,1,5,16,30,tzinfo=timezone.utc).timestamp())
        self.ntp=Mock(return_value=(self.utc,self.mono))
        self.signed=Mock(side_effect=lambda _: self.measurement())
        self.ctx=TimeContext(self.ntp,lambda:self.mono,signed_sampler=self.signed)
        self.fields={"user":{"location":"İstanbul","timezone_kind":"iana","zone":"Europe/Istanbul","offset_minutes":None},
                     "machine":{"location":"Frankfurt","timezone_kind":"iana","zone":"Europe/Berlin","offset_minutes":None},
                     "remember":False,"confirm":True}

    def measurement(self):
        return Measurement(tuple(Assertion(provider,SignedSample(self.utc,3,self.mono,self.mono))
                                 for provider in CHAIN_SOURCES*2),self.mono)

    def done(self):
        thread=self.ctx._signed._worker
        self.assertIsNotNone(thread)
        thread.join(2)
        self.assertFalse(thread.is_alive())
        return self.ctx.snapshot(self.binding)

    def test_explicit_opt_in_and_separate_user_machine_time(self):
        self.ctx.configure(self.binding,self.fields)
        self.ctx.context_for_turn(self.binding)
        self.signed.assert_not_called()
        self.ntp.assert_not_called()
        with patch("time.time",side_effect=AssertionError("wall clock forbidden")):
            self.ctx.sync(self.binding,{"confirm":True,"mode":"signed"})
            result=self.done()
            self.assertEqual(result["source"],SIGNED_SOURCE)
            self.assertEqual(result["source_count"],3)
            self.assertFalse(result["system_time_authority"])
            self.assertEqual(result["uncertainty_seconds"],3)
            self.assertIn("19:30:00",direct_clock_answer("Saat kaç?",result))
            self.assertIn("17:30:00",direct_clock_answer("Sunucuda saat kaç?",result))
            self.assertIn("±3",direct_clock_answer("Saat kaç?",result))
            self.assertIn(SIGNED_SOURCE,chat_system_prompt("",time_context=result))
            self.mono+=31
            updated=self.ctx.snapshot(self.binding)
            self.assertIn("19:30:31",updated["user"]["local_time"])
            self.assertGreaterEqual(updated["uncertainty_seconds"],3)
        self.ntp.assert_not_called()
        self.assertEqual(self.signed.call_count,1)

    def test_no_fallback_when_signed_unavailable(self):
        self.ctx.configure(self.binding,self.fields)
        self.signed.side_effect=MeasurementError("UNAVAILABLE","WORKER_DEADLINE")
        self.ctx.sync(self.binding,{"confirm":True,"mode":"signed"})
        result=self.done()
        self.assertEqual(result["source"],"unavailable")
        self.ctx.context_for_turn(self.binding)
        self.ntp.assert_not_called()
        # NTP only after a separate explicit request.
        result=self.ctx.sync(self.binding,{"confirm":True,"mode":"ntp"})
        self.assertEqual(result["source"],"crosschecked_unauthenticated_ntp")
        self.assertEqual(self.ntp.call_count,2)

    def test_revocation_cancels_inflight_and_discards_result(self):
        started=Event()
        def collect(cancel):
            started.set()
            self.assertTrue(cancel.wait(2))
            return self.measurement()
        self.signed.side_effect=collect
        self.ctx.configure(self.binding,self.fields)
        pending=self.ctx.sync(self.binding,{"confirm":True,"mode":"signed"})
        self.assertEqual(pending["measurement_status"],"measuring")
        self.assertTrue(started.wait(1))
        self.ctx.forget()
        self.assertFalse(self.done()["configured"])
        self.ctx.context_for_turn(self.binding)
        self.assertEqual(self.signed.call_count,1)
        self.ntp.assert_not_called()

    def test_source_switch_does_not_reuse_ntp_anchor(self):
        self.ctx.configure(self.binding,self.fields)
        self.assertEqual(self.ctx.sync(self.binding,{"confirm":True})["source"],"crosschecked_unauthenticated_ntp")
        self.signed.side_effect=MeasurementError("UNAVAILABLE","WORKER_DEADLINE")
        self.ctx.sync(self.binding,{"confirm":True,"mode":"signed"})
        self.assertEqual(self.done()["source"],"unavailable")
        self.assertEqual(self.ntp.call_count,2)

    def test_signed_estimate_expiry_and_no_network_on_status(self):
        self.ctx.configure(self.binding,self.fields)
        self.ctx.sync(self.binding,{"confirm":True,"mode":"signed"})
        self.done()
        self.mono+=601
        self.assertEqual(self.ctx.snapshot(self.binding)["source"],"unavailable")
        self.assertEqual(self.signed.call_count,1)
        self.ctx.context_for_turn(self.binding)
        self.assertEqual(self.done()["source"],SIGNED_SOURCE)
        self.assertEqual(self.signed.call_count,2)

    def test_date_uncertainty_at_midnight_only_for_affected_profile(self):
        self.utc=int(datetime(2026,1,5,21,0,tzinfo=timezone.utc).timestamp())
        self.ctx.configure(self.binding,self.fields)
        self.ctx.sync(self.binding,{"confirm":True,"mode":"signed"})
        row=self.done()
        self.assertTrue(row["user"]["date_uncertain"])
        self.assertFalse(row["machine"]["date_uncertain"])
        self.assertIn("belirsiz",direct_clock_answer("Bugün tarih ne?",row))
        self.assertIn("05.01.2026",direct_clock_answer("Sunucuda bugün tarih ne?",row))

    def test_other_binding_denied_and_explicit_mode_only(self):
        self.ctx.configure(self.binding,self.fields)
        with self.assertRaises(PermissionError):
            self.ctx.sync(object(),{"confirm":True,"mode":"signed"})
        with self.assertRaises(ValueError):
            self.ctx.sync(self.binding,{"confirm":True,"mode":"auto"})
        self.signed.assert_not_called()


class SignedTransportCancellationTests(unittest.TestCase):
    def test_missing_locked_crypto_denies_before_network(self):
        with patch("services.roughtime_transport.signed_dependencies_ready",return_value=False), patch(
                "services.roughtime_chain.measure_chain",side_effect=AssertionError("no network")):
            with self.assertRaisesRegex(MeasurementError,"SIGNED_CRYPTO_UNAVAILABLE"):
                measure_signed_time(Event())

    def test_cancel_before_spawn(self):
        cancel=Event();cancel.set()
        with patch.object(subprocess,"Popen",side_effect=AssertionError("no process")):
            with self.assertRaisesRegex(DeliveryUnavailable,"CANCELLED"):
                _child_exchange(CHAIN_SOURCES[0],make_request(CHAIN_SOURCES[0].key),2,cancel)

    def test_cancel_terminates_fixed_worker(self):
        from unittest.mock import MagicMock
        cancel=Event()
        proc=MagicMock()
        proc.__enter__.return_value=proc
        proc.poll.return_value=None
        def first(*args,**kwargs):
            cancel.set()
            raise subprocess.TimeoutExpired("qa",.2)
        proc.communicate.side_effect=[subprocess.TimeoutExpired("qa",.2),(b"",b"")]
        def communicate(*args,**kwargs):
            if not cancel.is_set():
                cancel.set()
                raise subprocess.TimeoutExpired("qa",.2)
            return b"",b""
        proc.communicate.side_effect=communicate
        with patch.object(subprocess,"Popen",return_value=proc):
            with self.assertRaisesRegex(DeliveryUnavailable,"CANCELLED"):
                _child_exchange(CHAIN_SOURCES[0],make_request(CHAIN_SOURCES[0].key),2,cancel)
        proc.kill.assert_called_once()


if __name__=="__main__":
    unittest.main()
