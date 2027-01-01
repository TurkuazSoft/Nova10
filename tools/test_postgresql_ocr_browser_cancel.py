# Dosya Yolu: REPO_ROOT/tools/test_postgresql_ocr_browser_cancel.py
# Amac: OCR browser iptal onayi ve worker release sirasi regresyonu.
# Modul - Python Test | BURAK DEV STANDARD
from contextlib import contextmanager
from threading import Event,Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from tools.verify_postgresql_ocr_browser import cancel_via_browser
from tools.verify_postgresql_ocr_preview import FixedOcrBridge,PNG
from tools.postgresql_qa_diagnostics import safe_child_codes

ORIGIN="http://127.0.0.1:9999"


class CancelOrdering(unittest.TestCase):
    def fixture(self):
        native=Mock(engine_sha256="a"*64)
        native.recognize.return_value=b"native"
        bridge=FixedOcrBridge(native)
        bridge.arm(blocked=True)
        cancelled=Event()
        thread=Thread(target=bridge.recognize,args=(PNG,cancelled,lambda:not cancelled.is_set()))
        thread.start()
        self.addCleanup(thread.join,6)
        self.addCleanup(bridge.release.set)
        self.assertTrue(bridge.entered.wait(2))
        return native,bridge,cancelled,thread

    def test_old_click_releases_before_server_ack(self):
        native,bridge,cancelled,thread=self.fixture()
        # A click returns before asynchronous HTTP has delivered cancellation.
        # Hold that delivery until the worker has observed admission.
        bridge.release.set();thread.join(2)
        cancelled.set()
        self.assertFalse(thread.is_alive())
        self.assertIs(bridge.allowed_after,True)
        native.recognize.assert_called_once()

    def test_wait_for_exact_http_ack_then_release(self):
        native,bridge,cancelled,thread=self.fixture()
        button=Mock()
        test=self
        class Page:
            @contextmanager
            def expect_response(self,predicate,timeout):
                test.assertEqual(timeout,5000)
                response=SimpleNamespace(url=ORIGIN+"/api/knowledge/cancel",request=SimpleNamespace(method="POST"),
                        status=200,json=lambda:{"ok":True,"cancelled":True})
                test.assertTrue(predicate(response))
                test.assertFalse(predicate(SimpleNamespace(url=ORIGIN+"/api/knowledge/status",request=SimpleNamespace(method="GET"))))
                test.assertFalse(predicate(SimpleNamespace(url=response.url,request=SimpleNamespace(method="GET"))))
                class Wait:
                    @property
                    def value(self):
                        button.click.assert_called_once_with(timeout=4000)
                        test.assertFalse(bridge.release.is_set())
                        test.assertIsNone(bridge.allowed_after)
                        cancelled.set()
                        return response
                yield Wait()
        cancel_via_browser(Page(),button,ORIGIN,bridge)
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertIs(bridge.allowed_after,False)
        native.recognize.assert_not_called()
        self.assertEqual(bridge.actual_calls,0)

    def test_refusal_does_not_release(self):
        for status,body in ((403,{"ok":False}),(200,{"ok":True,"cancelled":False}),(200,{"cancelled":True})):
            with self.subTest(status=status,body=body):
                page=Mock()
                response=Mock(status=status);response.json.return_value=body
                @contextmanager
                def pending(*_,**__):
                    yield SimpleNamespace(value=response)
                page.expect_response.side_effect=pending
                bridge=FixedOcrBridge()
                bridge.arm(blocked=True)
                with self.assertRaisesRegex(RuntimeError,"PG_OCR_BROWSER_CANCEL_ACK"):
                    cancel_via_browser(page,Mock(),ORIGIN,bridge)
                self.assertFalse(bridge.release.is_set())

    def test_diagnostics_are_fixed_and_stall_bounded(self):
        for code in ("PG_OCR_BROWSER_CANCEL_ACK","PG_OCR_BROWSER_CANCEL_REAP",
                     "PG_OCR_BROWSER_CANCEL_NO_NATIVE","PG_OCR_BROWSER_CANCEL_RENDER"):
            self.assertEqual(safe_child_codes("RuntimeError: "+code),(code,))
        for value in (True,0,16,"15"):
            with self.assertRaisesRegex(RuntimeError,"PG_OCR_STALL_BOUND"):
                FixedOcrBridge(stall_seconds=value)
        self.assertEqual(FixedOcrBridge().stall_seconds,5)
        self.assertEqual(FixedOcrBridge(stall_seconds=15).stall_seconds,15)


if __name__=="__main__":unittest.main()
