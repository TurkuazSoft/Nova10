# Dosya Yolu: REPO_ROOT/tools/test_postgresql_windows_private_root.py
# Amac: Owner-only native root ACL ve lease kontrati.
# Modul - Python Test | BURAK DEV STANDARD
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.portable_postgresql import PortablePostgreSQLError
from tools.postgresql_windows_private_root import (validate_acl,valid_user_sid,
    SYSTEM_SID,FULL_ACCESS,PrivateDirectory,create_private_directory,private_root_lease)

USER="S-1-5-21-1-2-3-1001"
OTHER="S-1-5-21-1-2-3-1002"


class PrivateRootContractTests(unittest.TestCase):
    def test_only_native_owner_and_system_protected_full_inheritance(self):
        good=[(0,3,FULL_ACCESS,USER),(0,3,FULL_ACCESS,SYSTEM_SID)]
        validate_acl(USER,USER,0x1004,good)
        validate_acl(USER,USER,0x1404,list(reversed(good)))
        for owner,control,aces in (
            (OTHER,0x1004,good),(USER,4,good),(USER,0x1000,good),
            (USER,0x1004,good+[(0,3,FULL_ACCESS,"S-1-1-0")]),
            (USER,0x1004,[good[0],good[0]]),
            (USER,0x1004,[good[0],(0,0x13,FULL_ACCESS,SYSTEM_SID)]),
            (USER,0x1004,[good[0],(1,3,FULL_ACCESS,SYSTEM_SID)]),
            (USER,0x1004,[good[0],(0,3,0x120089,SYSTEM_SID)]),
        ):
            with self.assertRaises(PortablePostgreSQLError):
                validate_acl(owner,USER,control,aces)

    def test_user_sid_is_not_arbitrary_sddl(self):
        self.assertTrue(valid_user_sid(USER))
        self.assertTrue(valid_user_sid("S-1-12-1-1-2-3-4"))
        for sid in (SYSTEM_SID,"S-1-1-0","SY",USER+"(A;;FA;;;WD)",
                    "S-1-5-21-9999999999-2-3-4",None):
            self.assertFalse(valid_user_sid(sid))

    def test_nonwindows_denies_without_native_side_effects(self):
        if os.name!="nt":
            with patch("tools.postgresql_windows_private_root._api") as api:
                with self.assertRaisesRegex(PortablePostgreSQLError,"WINDOWS_REQUIRED"):
                    create_private_directory(Path("."),"postgresql")
                with self.assertRaisesRegex(PortablePostgreSQLError,"WINDOWS_REQUIRED"):
                    PrivateDirectory(Path("."))
                api.assert_not_called()

    @unittest.skipUnless(os.name=="nt","requires native Windows ACL")
    def test_native_fresh_open_existing_refusal_and_lease(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve()
            path=create_private_directory(base,"cluster")
            with PrivateDirectory(path):
                with self.assertRaises(OSError):
                    path.rename(base/"moved")
            with self.assertRaisesRegex(PortablePostgreSQLError,"EXISTS"):
                create_private_directory(base,"cluster")
            with private_root_lease(path):
                with self.assertRaisesRegex(PortablePostgreSQLError,"LEASE_BUSY"):
                    with private_root_lease(path):
                        self.fail("competing lease accepted")
            with private_root_lease(path):
                pass
            self.assertEqual({p.name for p in path.iterdir()},{"runtime.lock"})
