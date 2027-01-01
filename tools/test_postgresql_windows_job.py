# Dosya Yolu: REPO_ROOT/tools/test_postgresql_windows_job.py
# Amac: Windows native Job custody metadata contracts.
# Modul - Python Test | BURAK DEV STANDARD
import os
from pathlib import PureWindowsPath
import socket
import struct
import unittest
from unittest.mock import patch, Mock

from tools.portable_postgresql import PortablePostgreSQLError
from tools.postgresql_windows_job import WindowsPostgresJob, parse_postmaster, matching_listener, closed_port_state, _Accounting


class NativeJobContractTests(unittest.TestCase):
    def setUp(self):
        self.pgdata=PureWindowsPath("E:/Nova Test/pg/db")
        self.port=53124
        self.raw=b"1234\nE:/Nova Test/pg/db\n1760000000\n53124\n\n127.0.0.1\n 1 2\nready   \n"
        self.row=(2,int.from_bytes(socket.inet_aton("127.0.0.1"),"little"),socket.htons(self.port),0,0,1234)

    def table(self,*rows):
        return struct.pack("<I",len(rows))+b"".join(struct.pack("<6I",*r) for r in rows)

    def test_pid_metadata_is_not_ownership(self):
        self.assertEqual(parse_postmaster(self.raw,self.pgdata,self.port),1234)
        named=self.raw.replace(b"Nova Test","Nova Türkçe".encode()).replace(b"\n",b"\r\n")
        self.assertEqual(parse_postmaster(named,PureWindowsPath("E:/Nova Türkçe/pg/db"),self.port),1234)
        for raw in (self.raw.replace(b"1234",b"-123"),self.raw.replace(b"53124",b"53125"),
                    self.raw.replace(b"Nova Test",b"other"),self.raw.replace(b"127.0.0.1",b"0.0.0.0"),
                    self.raw.replace(b"ready",b"standby"),self.raw+b"extra",b"x"*8193):
            with self.assertRaises(PortablePostgreSQLError):
                parse_postmaster(raw,self.pgdata,self.port)

    def test_ipv4_listener_exact_job_pid(self):
        self.assertTrue(matching_listener(self.table(self.row),self.port,1234))
        self.assertFalse(matching_listener(self.table(self.row),self.port,1235))
        self.assertFalse(matching_listener(self.table(self.row,self.row),self.port,1234))
        self.assertFalse(matching_listener(self.table((2,0,*self.row[2:])),self.port,1234))
        self.assertTrue(matching_listener(self.table(self.row,(2,0,socket.htons(12345),0,0,987)),self.port,1234))
        with self.assertRaises(PortablePostgreSQLError):
            matching_listener(self.table(self.row)[:-1],self.port,1234)

    def test_abort_distinguishes_exact_time_wait_and_live_endpoint(self):
        self.assertEqual(closed_port_state(self.table(),self.port,bind_error=0),"FREE")
        # Winsock may deny exclusive bind while a previous accepted TCP
        # connection is in TIME_WAIT. Neither state is a live listener.
        loopback=self.row[1]
        residue=(11,loopback,self.row[2],loopback,socket.htons(12345),0)
        for code in (10013,10048):
            self.assertEqual(closed_port_state(self.table(residue),self.port,bind_error=code),
                             "TIME_WAIT_NOT_REUSABLE")
            self.assertEqual(closed_port_state(self.table(),self.port,bind_error=code),
                             "BIND_UNEXPLAINED")
        for row in (self.row,(5,loopback,self.row[2],loopback,0,1234),
                    (11,loopback,self.row[2],0,0,0),(11,0,self.row[2],loopback,0,0)):
            self.assertEqual(closed_port_state(self.table(residue,row),self.port,bind_error=10048),
                             "LIVE_OR_UNKNOWN")
        self.assertEqual(closed_port_state(self.table(residue),self.port,bind_error=10049),
                         "BIND_UNEXPLAINED")
        with self.assertRaises(PortablePostgreSQLError):
            closed_port_state(b"bad",self.port,bind_error=0)

    def test_non_windows_refuses_before_native(self):
        if os.name!="nt":
            with patch("tools.postgresql_windows_job.PortablePostgreSQLInstaller") as installer:
                with self.assertRaisesRegex(PortablePostgreSQLError,"WINDOWS_REQUIRED"):
                    WindowsPostgresJob(None,None,self.port)
                installer.assert_not_called()

    def test_failed_stop_aborts_only_own_job(self):
        job=WindowsPostgresJob.__new__(WindowsPostgresJob)
        job._job=10;job._postmaster=20
        job._leases=Mock()
        job._k=Mock();job._k.TerminateJobObject.return_value=True
        job._k.WaitForSingleObject.return_value=0
        job._active=Mock(side_effect=[1,0])
        job.assert_running=Mock(side_effect=PortablePostgreSQLError("PG_JOB_LISTENER"))
        job._ctl=Mock()
        with self.assertRaisesRegex(PortablePostgreSQLError,"PG_JOB_LISTENER"):
            job.stop()
        job._ctl.assert_not_called()
        job._k.TerminateJobObject.assert_called_once_with(10,1)
        self.assertIsNone(job._postmaster);self.assertIsNone(job._job)
        job.abort()
        job._k.TerminateJobObject.assert_called_once()

    def test_arbitrary_command_refused_before_native_import(self):
        job=WindowsPostgresJob.__new__(WindowsPostgresJob)
        job._start_args=("pg_ctl","-D","safe","start")
        job._stop_args=("pg_ctl","-D","safe","-m","fast","-w","stop")
        for args in (("pg_ctl","-D","other","stop"),("pg_ctl","register"),("cmd","start")):
            with self.assertRaisesRegex(PortablePostgreSQLError,"PG_JOB_COMMAND"):
                job._ctl(args)
