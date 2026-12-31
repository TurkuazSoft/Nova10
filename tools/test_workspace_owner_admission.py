# Dosya Yolu: REPO_ROOT/tools/test_workspace_owner_admission.py
# Amac: Native owner binding varsayilan red ve yeniden esleme testleri
# Modul - Python Test | Version: 0.1.0
from contextlib import contextmanager
from dataclasses import replace
import unittest

from services.project_memory_session import WindowsAccountObservation
from services.web_workspace_session import WorkspaceSession
from services.workspace_owner_admission import WorkspaceOwnerAdmission, WorkspaceOwnerEnrollment

UUID="10000000-0000-0000-0000-000000000001"
SID="1"*64


class Reader:
    row=WorkspaceOwnerEnrollment(UUID,SID,1,True)
    locked=False

    def lookup(self,sid):
        return self.row if self.row and self.row.sid_sha256==sid else None

    @contextmanager
    def hold(self,expected):
        self.locked=True
        try: yield self.row==expected
        finally: self.locked=False


class WorkspaceOwnerTests(unittest.TestCase):
    def setUp(self):
        self.repo=Reader()
        self.obs=WindowsAccountObservation(SID,(1,2),1)
        self.admission=WorkspaceOwnerAdmission(self.repo,observe=lambda:self.obs)
        self.now=0
        self.session=WorkspaceSession(clock=lambda:self.now)
        self.session.start()

    def pair(self):
        return self.session.login(self.session.issue(bind=self.admission.bind))

    def read(self,token,proof):
        def scoped(binding):
            with self.admission.hold(binding) as owner:
                self.assertTrue(self.repo.locked)
                return owner
        return self.session.run_bound(token,proof,scoped)

    def test_opaque_binding_and_csrf(self):
        token,proof=self.pair()
        self.assertEqual(self.read(token,proof),UUID)
        for invalid in (None,UUID,object()):
            with self.assertRaises(PermissionError):
                self.admission.current_owner(invalid)
        with self.assertRaises(PermissionError): self.read(token,"bad")

    def test_expiry_and_logout(self):
        token,proof=self.pair()
        self.now=901
        with self.assertRaises(PermissionError): self.read(token,proof)
        token,proof=self.pair()
        self.assertTrue(self.session.logout(token,proof,revoke=self.admission.revoke))
        with self.assertRaises(PermissionError): self.read(token,proof)

    def test_revision_and_repair(self):
        token,proof=self.pair()
        self.repo.row=replace(self.repo.row,revision=2,active=False)
        with self.assertRaises(PermissionError): self.read(token,proof)
        with self.assertRaises(PermissionError): self.pair()
        self.repo.row=replace(self.repo.row,revision=3,active=True)
        with self.assertRaises(PermissionError): self.read(token,proof)
        self.assertEqual(self.read(*self.pair()),UUID)

    def test_changed_native_logon_and_missing_account(self):
        token,proof=self.pair()
        self.obs=WindowsAccountObservation(SID,(2,3),1)
        with self.assertRaises(PermissionError): self.read(token,proof)
        self.assertEqual(self.read(*self.pair()),UUID)
        self.obs=None
        with self.assertRaises(PermissionError): self.pair()

    def test_failed_lock_denies(self):
        token,proof=self.pair()
        @contextmanager
        def refused(_):
            yield False
        self.repo.hold=refused
        with self.assertRaises(PermissionError): self.read(token,proof)

    def test_enrollment_validation(self):
        for changes in ({"owner_id":"untrusted"}, {"sid_sha256":"bad"},
                        {"revision":True}, {"active":1}):
            with self.assertRaises(ValueError): replace(self.repo.row,**changes)


if __name__=="__main__":
    unittest.main()
