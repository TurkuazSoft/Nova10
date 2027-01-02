# Dosya Yolu: REPO_ROOT/tools/test_windows_research_listener.py
# Amac: Yerel arama icin exact TCP tuple ve process custody regresyonu.
# Modul - Python Test | Version: 0.1.0
# Aciklama: Native Windows socket/process kontrolu ve ayrilmis owner fixture.
# Bagimli Oldugu Katman: Windows | Research | Tests
import io
import os
import socket
import struct
import subprocess
import sys
import unittest
from queue import Queue
from threading import Thread
from unittest.mock import Mock, patch

from services.project_memory_session import WindowsAccountObservation
from services.web_workspace_research import WorkspaceResearch, _Search
from tools.postgresql_local_workspace import select_owner_research
from tools.portable_postgresql import PortablePostgreSQLError
from tools.windows_research_listener import (WindowsResearchListener, _NativePeerCustody, _ProcessRef,
    listener_pid, reverse_peer, _LOOP, _tcp_table)
from tools.windows_memory_account import _read_process_identity

PORT=9182
CLIENT=39512
PID=1234
OWNER=WindowsAccountObservation("a"*64,(1,2),1)


def table(*rows):
    return struct.pack("<I",len(rows))+b"".join(struct.pack("<6I",*row) for row in rows)


def listen(port=PORT,pid=PID,addr=_LOOP):
    return (2,addr,socket.htons(port),0,0,pid)


def accepted(port=PORT,client=CLIENT,pid=PID,state=5):
    return (state,_LOOP,socket.htons(port),_LOOP,socket.htons(client),pid)


class ParserAndConsent(unittest.TestCase):
    def test_exact_listener_and_reverse_tuple(self):
        self.assertEqual(listener_pid(table(listen(),listen(port=PORT+1)),PORT),PID)
        self.assertTrue(reverse_peer(table(accepted(),accepted(client=CLIENT+1,pid=9)),PORT,CLIENT,PID))
        self.assertFalse(reverse_peer(table(accepted(client=CLIENT+1)),PORT,CLIENT,PID))
        for raw in (table(),table(listen(addr=0)),table(listen(),listen(pid=9)),table(listen(pid=0)),b"bad"):
            with self.assertRaises(PermissionError):
                listener_pid(raw,PORT)
        for raw in (table(accepted(pid=9)),table(accepted(state=6)),table(accepted(),accepted()),b"bad"):
            with self.assertRaises(PermissionError):
                reverse_peer(raw,PORT,CLIENT,PID)

    def test_explicit_console_selection_deny_and_owner_loss(self):
        peer=Mock(port=PORT,label="fixture.exe")
        with patch("tools.postgresql_local_workspace.read_windows_account",return_value=OWNER) as observe, \
             patch("tools.windows_research_listener.WindowsResearchListener",return_value=peer) as factory, \
             patch("tools.postgresql_local_workspace._confirm",return_value=False) as confirm:
            def select(value):
                return select_owner_research(before=OWNER,source=io.StringIO(value),output=io.StringIO())
            self.assertIsNone(select(""))
            factory.assert_not_called()
            confirm.return_value=True
            for invalid in ("80\n","123456\n","01234\n","http\n","\n"):
                self.assertIsNone(select(invalid))
            factory.assert_not_called()
            with self.assertRaises(PortablePostgreSQLError):
                select("123456789012")
            confirm.side_effect=[True,False]
            self.assertIsNone(select("9182\n"))
            peer.close.assert_called_once()
            peer.reset_mock()
            confirm.side_effect=[True,True]
            self.assertIs(select("9182\n"),peer)
            factory.assert_called_with(PORT,OWNER)
            peer.check_listener.assert_called_once()
            peer.close.assert_not_called()
            confirm.side_effect=[True,True]
            observe.side_effect=[OWNER,OWNER,OWNER,None]
            with self.assertRaises(PortablePostgreSQLError):
                select("9182\n")
            peer.close.assert_called_once()


    def test_raw_native_custody_is_not_a_product_owner_grant(self):
        raw=_NativePeerCustody.__new__(_NativePeerCustody)
        raw.port=PORT
        with self.assertRaises(ValueError):
            WorkspaceResearch(local_only=True,admitted_local_peer=raw)

    def test_second_native_table_failure_disables_optional_service(self):
        ref=Mock(pid=PID)
        ref.identity.return_value=(OWNER.sid_sha256,OWNER.authentication_id,OWNER.console_session_id)
        with patch("tools.postgresql_local_workspace.read_windows_account",return_value=OWNER), \
             patch("tools.postgresql_local_workspace._confirm",return_value=True), \
             patch("tools.windows_research_listener.read_windows_account",return_value=OWNER), \
             patch("tools.windows_research_listener._ProcessRef",return_value=ref), \
             patch("tools.windows_research_listener._tcp_table",side_effect=[
                 table(listen()),PortablePostgreSQLError("table-failed")]):
            # Use a real construction with a fixture observer, not a mocked receipt.
            with patch("tools.windows_research_listener.WindowsResearchListener",
                       side_effect=lambda port,before: WindowsResearchListener(port,before,_observe=lambda:OWNER)):
                output=io.StringIO()
                self.assertIsNone(select_owner_research(before=OWNER,source=io.StringIO("9182\n"),output=output))
            ref.close.assert_called_once()
            self.assertIn("Web Search",output.getvalue())


@unittest.skipUnless(os.name=="nt","native Windows socket and process custody")
class NativeWindowsPeer(unittest.TestCase):
    def test_actual_windows_reverse_tcp_and_held_process(self):
        # Own listening and accepted sockets; no real external provider or account consent.
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as server:
            server.bind(("127.0.0.1",0))
            server.listen(1)
            port=server.getsockname()[1]
            self.assertEqual(listener_pid(_tcp_table(),port),os.getpid())
            ref=_ProcessRef(os.getpid())
            self.addCleanup(ref.close)
            self.assertIsNotNone(ref.identity())
            self.assertEqual(ref.identity(),_read_process_identity())
            self.assertTrue(ref.label())
            with socket.create_connection(("127.0.0.1",port),timeout=3) as client:
                conn,_=server.accept()
                with conn:
                    from time import monotonic,sleep
                    deadline=monotonic()+.75
                    while monotonic()<deadline:
                        raw=_tcp_table(all_states=True)
                        if reverse_peer(raw,port,client.getsockname()[1],os.getpid()):
                            break
                        sleep(.025)
                    else:
                        self.fail("native reverse tuple absent")
                    with self.assertRaises(PermissionError):
                        reverse_peer(raw,port,client.getsockname()[1],os.getpid()+1)
            ref.close()
            with self.assertRaises(PermissionError):
                ref.check()

    def test_live_original_process_does_not_authorize_replacement(self):
        # Fixed QA-only process and a real exclusive listener, no HTTP or credentials.
        code=("import socket,sys\n"
              "s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)\n"
              "s.bind(('127.0.0.1',0));s.listen(1);print(s.getsockname()[1],flush=True)\n"
              "assert sys.stdin.readline()=='close\\n';s.close();print('closed',flush=True)\n"
              "sys.stdin.readline()\n")
        child=subprocess.Popen([sys.executable,"-I","-B","-u","-c",code],
                               stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        def line():
            result=Queue(maxsize=1)
            Thread(target=lambda:result.put(child.stdout.readline()),daemon=True).start()
            return result.get(timeout=5)
        try:
            port=int(line())
            self.assertEqual(listener_pid(_tcp_table(),port),child.pid)
            ref=_ProcessRef(child.pid)
            self.addCleanup(ref.close)
            self.assertIsNotNone(ref.identity())
            self.assertEqual(ref.identity(),_read_process_identity())
            child.stdin.write("close\n");child.stdin.flush()
            self.assertEqual(line().strip(),"closed")
            ref.check()
            with socket.socket() as replacement:
                replacement.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                replacement.bind(("127.0.0.1",port));replacement.listen(1)
                self.assertEqual(listener_pid(_tcp_table(),port),os.getpid())
                with socket.create_connection(("127.0.0.1",port),timeout=3) as client:
                    conn,_=replacement.accept()
                    with conn:
                        from time import monotonic,sleep
                        deadline=monotonic()+.75
                        while monotonic()<deadline:
                            raw=_tcp_table(all_states=True)
                            if reverse_peer(raw,port,client.getsockname()[1],os.getpid()):
                                break
                            sleep(.025)
                        else:self.fail("replacement reverse tuple absent")
                        with self.assertRaises(PermissionError):
                            reverse_peer(raw,port,client.getsockname()[1],child.pid)
                        ref.check()
            child.stdin.write("exit\n");child.stdin.flush()
            self.assertEqual(child.wait(timeout=5),0)
            with self.assertRaises(PermissionError):
                ref.check()
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
            child.stdin.close();child.stdout.close()


if __name__=="__main__":unittest.main()
