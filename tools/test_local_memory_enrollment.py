# Dosya Yolu: REPO_ROOT/tools/test_local_memory_enrollment.py
# Amac: Ilk yerel hafiza kurulumu ve authority izolasyonu regresyonu
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gercek gecici SQLite, sentetik Windows token; Windows kabul degil
# Bagimli Oldugu Katman: Service | Repository | Test

from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from repositories.sqlite_principal_repository import SqlitePrincipalRepository
from repositories.sqlite_project_memory import SQLiteProjectMemory
from services.contracts import (MEMORY_ONLY_AUTHORITY_PROFILE, PresenceLease, PresenceState, PrivilegedAction,
                                Principal, PrincipalStatus)
from services.goal_admission_contracts import (GoalAdmissionConfig, GoalAdmissionRequest,
                                               GoalAuthorityProfileConfig)
from services.goal_authority_profile_policy_service import GoalAuthorityProfilePolicyService
from services.identity_service import IdentityService
from services.local_memory_enrollment import LocalMemoryEnrollment, EnrollmentPreview
from services.presence_service import PresenceService
from services.project_memory import MemoryConflict, MemoryRecord, MemoryDraft, Evidence, Kind
from services.project_memory_membership import MemoryProjectMembership, MemoryMembershipGuard
from services.project_memory_session import WindowsAccountObservation, WindowsMemoryAccount, WindowsMemorySession
from services.web_workspace_memory_catalog import WorkspaceMemoryCatalog
from tools.application_paths import default_config_directory
from tools.runtime_composition_root import RuntimeCompositionRoot
from tools.system_clock import SystemClock
from tools.workspace_memory_handoff import confirm_memory_enrollment, confirm_memory_grant, prepare_memory_scope, confirm_portable_memory_storage


class Terminal(StringIO):
    def isatty(self):
        return True


class LocalMemoryEnrollmentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / "principal.sqlite3"
        self.identity = SqlitePrincipalRepository(str(self.path), 5000)
        self.identity.initialize()
        self.memory = SQLiteProjectMemory(self.root / "memory.sqlite3")
        self.memory.initialize()
        self.original = WindowsAccountObservation("a" * 64, (42, 0), 1)
        self.observe = Mock(return_value=self.original)
        self.enrollment = LocalMemoryEnrollment(self.identity, self.memory, observe=self.observe)
        self.catalog = WorkspaceMemoryCatalog(self.identity, self.memory, observe=self.observe)
        self.now = datetime.now(timezone.utc)

    def count(self, table):
        with closing(sqlite3.connect(self.path)) as conn:
            return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def assert_empty(self):
        for table in ("principals", "memory_windows_accounts", "memory_project_memberships", "principal_presence"):
            self.assertEqual(self.count(table), 0)

    def created(self):
        approve = Mock(return_value=True)
        self.assertEqual(self.enrollment.enroll(approve), "created")
        preview = approve.call_args.args[0]
        principal = self.identity.get_principal(preview.principal_id)
        member = self.identity.get_memory_membership(preview.project_id, preview.principal_id)
        return preview, principal, member

    def test_new_identity_is_memory_only_and_catalog_visible(self):
        preview, principal, member = self.created()
        self.assertEqual(principal.status, PrincipalStatus.MEMORY_ONLY)
        self.assertEqual(principal.authority_profile_id, MEMORY_ONLY_AUTHORITY_PROFILE)
        self.assertEqual(self.catalog.projects().projects, (member,))
        self.assertEqual(self.catalog.records(member), ())
        self.assertFalse(self.memory.has_project_history(preview.project_id))
        self.assertEqual(self.count("principal_presence"), 0)
        self.assertFalse(IdentityService(self.identity).require_active_principal(principal.principal_id).allowed)
        face = Mock()
        presence=PresenceService(self.identity, face, 60, SystemClock())
        self.assertFalse(presence.verify_and_refresh(principal.principal_id).allowed)
        for action in PrivilegedAction:
            self.assertFalse(presence.authorize_privileged_action(principal.principal_id,action).allowed)
        face.verify.assert_not_called()
        broad = GoalAuthorityProfileConfig(100, frozenset({"*"}), frozenset({"*"}))
        policy = GoalAuthorityProfilePolicyService(GoalAdmissionConfig(60,0,100,100,1,1,
            {MEMORY_ONLY_AUTHORITY_PROFILE: broad}))
        request = GoalAdmissionRequest(principal.principal_id, "fixture", frozenset({"windows.list"}),
                                       frozenset({"aura:desktop:local"}), 1)
        self.assertFalse(policy.authorize(principal, request).allowed)
        self.assertFalse(policy.authorize(replace(principal, status=PrincipalStatus.ACTIVE), request).allowed)
        with self.assertRaises(PermissionError):
            self.identity.save_presence(PresenceLease(principal.principal_id, PresenceState.ACTIVE,
                                                       self.now, self.now + timedelta(seconds=60)))
        session = WindowsMemorySession(self.identity, principal.principal_id, observe=self.observe)
        self.assertTrue(session.authenticate(principal.principal_id, session.session_id))
        session.close()

    def test_cancel_without_writes(self):
        with self.assertRaisesRegex(PermissionError, "CANCELLED"):
            self.enrollment.enroll(lambda _: False)
        self.assert_empty()

    def test_absent_or_changed_windows_observation_denied(self):
        approve = Mock(return_value=True)
        self.observe.return_value = None
        with self.assertRaisesRegex(PermissionError, "LOCAL_WINDOWS_REQUIRED"):
            self.enrollment.enroll(approve)
        approve.assert_not_called()
        self.observe.side_effect = [self.original, replace(self.original, authentication_id=(43,0))]
        with self.assertRaisesRegex(PermissionError, "DENIED"):
            self.enrollment.enroll(approve)
        self.assert_empty()

    def test_repeat_returns_existing_without_approval_or_new_project(self):
        preview, principal, member = self.created()
        approve = Mock(return_value=True)
        self.assertEqual(self.enrollment.enroll(approve), "existing")
        approve.assert_not_called()
        self.assertEqual(self.catalog.projects().projects, (member,))
        self.assertEqual(self.count("principals"), 1)

    def test_legacy_existing_account_preserved(self):
        old = Principal("fixture-legacy", PrincipalStatus.ACTIVE, "owner-default", self.now)
        self.identity.upsert_principal(old)
        self.identity.set_memory_windows_account(WindowsMemoryAccount(old.principal_id,
            self.original.sid_sha256, 1, True), None)
        member = MemoryProjectMembership("fixture-legacy-project", old.principal_id, 1, True)
        self.identity.set_memory_membership(member, None)
        approve = Mock(return_value=True)
        self.assertEqual(self.enrollment.enroll(approve), "existing")
        approve.assert_not_called()
        self.assertEqual(self.identity.get_principal(old.principal_id), old)
        self.assertEqual(self.catalog.projects().projects, (member,))

    def test_no_promotion_extra_membership_or_account_reactivation(self):
        preview, principal, member = self.created()
        for attempted in (replace(principal, status=PrincipalStatus.ACTIVE),
                          replace(principal, status=PrincipalStatus.ACTIVE, authority_profile_id="owner-default")):
            with self.assertRaisesRegex(PermissionError, "ONLY_PRINCIPAL_DENIED"):
                self.identity.upsert_principal(attempted)
        with self.assertRaises(PermissionError):
            self.identity.set_memory_membership(replace(member, project_id="other"), None)
        account = self.identity.get_memory_windows_account(principal.principal_id)
        self.identity.set_memory_windows_account(replace(account, revision=2, active=False), 1)
        with self.assertRaises(PermissionError):
            self.identity.set_memory_windows_account(replace(account, revision=3), 2)
        with self.assertRaisesRegex(PermissionError, "CONFLICT"):
            self.enrollment.enroll(Mock(return_value=True))
        self.assertEqual(self.count("principals"), 1)

    def test_revoke_principal_preserves_tombstone_and_fails_closed(self):
        preview, principal, member = self.created()
        self.identity.upsert_principal(replace(principal, status=PrincipalStatus.REVOKED))
        self.assertFalse(MemoryMembershipGuard(self.identity).allows(member.project_id, member.principal_id, 1))
        self.assertFalse(self.identity.get_memory_windows_account(principal.principal_id).active)
        with self.assertRaises(PermissionError):
            self.identity.upsert_principal(principal)
        with self.assertRaisesRegex(PermissionError, "CONFLICT"):
            self.enrollment.enroll(Mock(return_value=True))
        self.assertEqual(self.count("principals"), 1)

    def test_collision_same_sid_during_approval_no_overwrite(self):
        def competing(preview):
            self.identity.enroll_local_memory("mem-local-"+"b"*32,
                                              "mem-project-"+"d"*32, self.original.sid_sha256)
            return True
        with self.assertRaisesRegex(PermissionError, "CONFLICT"):
            self.enrollment.enroll(competing)
        self.assertEqual(self.count("principals"), 1)
        self.assertEqual(self.count("memory_project_memberships"), 1)
        self.assertEqual(self.catalog.projects().principal_id, "mem-local-"+"b"*32)

    def test_atomic_rollback_on_failed_membership_insert(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""CREATE TRIGGER fixture_rollback BEFORE INSERT ON memory_project_memberships
                            BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
        with self.assertRaisesRegex(PermissionError, "CONFLICT"):
            self.enrollment.enroll(lambda _: True)
        self.assert_empty()

    def test_existing_project_history_including_tombstone_is_rejected(self):
        project = "mem-project-" + "b"*32
        record = MemoryRecord(project, "fixture-record", 1,
            MemoryDraft(Kind.PROJECT, "fixture", "fixture", Evidence.USER_APPROVED), self.now.isoformat())
        self.memory.create(record)
        self.memory.delete(project, record.record_id, 1)
        self.assertTrue(self.memory.has_project_history(project))
        self.assertEqual(self.memory.list_active_record_ids(project, 1), ())
        with patch("services.local_memory_enrollment.uuid4",
                   side_effect=[SimpleNamespace(hex="a"*32), SimpleNamespace(hex="b"*32)]):
            approve = Mock(return_value=True)
            with self.assertRaisesRegex(PermissionError, "CONFLICT"):
                self.enrollment.enroll(approve)
            approve.assert_not_called()
        self.assert_empty()

    def test_safe_guided_empty_project_separate_confirmation(self):
        composition = SimpleNamespace(workspace_memory_enrollment=self.enrollment, workspace_memory_catalog=self.catalog)
        output = Terminal()
        grant = prepare_memory_scope(composition, "enroll",
            source=Terminal("EVET\n1\nuser/theme\n\n"), output=output, is_stopping=lambda:False)
        self.assertEqual(grant.create_slots, frozenset({"user/theme"}))
        self.assertEqual(grant.list_ids, frozenset())
        self.assertFalse(grant.semantic_search)
        self.assertNotIn(self.original.sid_sha256, output.getvalue())
        self.assertFalse(confirm_memory_grant(grant, source=Terminal("HAYIR\n"), output=output))
        self.assertTrue(confirm_memory_grant(grant, source=Terminal("EVET\n"), output=output))
        self.assertEqual(self.count("principals"),1)

    def test_portable_storage_requires_local_interactive_consent_and_unchanged_account(self):
        output = Terminal()
        for source, observe in (
            (StringIO("EVET\n"), self.observe),
            (Terminal("HAYIR\n"), self.observe),
            (Terminal("EVET"), self.observe),
            (Terminal("EVET\n"), lambda: None),
            (Terminal("EVET\n"), Mock(side_effect=[self.original, None])),
        ):
            self.assertFalse(confirm_portable_memory_storage(source=source, output=output, observe=observe))
        self.assertTrue(confirm_portable_memory_storage(source=Terminal("EVET\n"),
            output=output, observe=self.observe))
        self.assertNotIn(self.original.sid_sha256, output.getvalue())
        self.assert_empty()

    def test_noninteractive_no_enrollment(self):
        present = EnrollmentPreview("mem-local-"+"a"*32,"mem-project-"+"b"*32)
        self.assertFalse(confirm_memory_enrollment(present,source=StringIO("EVET\n"),output=Terminal()))
        composition = SimpleNamespace(workspace_memory_enrollment=self.enrollment, workspace_memory_catalog=self.catalog)
        with self.assertRaises(PermissionError):
            prepare_memory_scope(composition, "enroll", source=StringIO("EVET\n"), output=Terminal(),
                                 is_stopping=lambda:False)
        self.assert_empty()

    def test_storage_override_denied_without_native_local_observation(self):
        with patch("tools.runtime_composition_root.read_windows_account", return_value=None), \
             patch("tools.runtime_composition_root.initialize_workspace") as workspace:
            with self.assertRaisesRegex(PermissionError,"LOCAL_WINDOWS_REQUIRED"):
                RuntimeCompositionRoot().build(default_config_directory(), enable_webui=True,
                                               workspace_memory_storage=True)
            workspace.assert_not_called()


if __name__ == "__main__":
    unittest.main()
