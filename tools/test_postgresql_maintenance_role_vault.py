# Dosya Yolu: REPO_ROOT/tools/test_postgresql_maintenance_role_vault.py
# Amac: Ayri telemetry kasa baglami ve varsayilan kapali host siniri
# Modul - Python Test | Version: 0.1.0
import os
import unittest
from unittest.mock import Mock,patch
from uuid import uuid4
from repositories.postgresql_product_identity import LOGIN_ROLES
from tools import postgresql_maintenance_role_vault as v,postgresql_role_vault as legacy
from tools.postgresql_workspace_host import _connect_fixed
from tools.portable_postgresql import PortablePostgreSQLError


class MaintenanceRoleVaultTests(unittest.TestCase):
    def test_distinct_domain_and_exact_native_seal(self):
        cid=str(uuid4())
        with patch.object(v,"_dpapi",side_effect=[b"opaque",b"a"*64]) as native:
            raw=v._seal(cid,"123","a"*64)
            self.assertEqual(raw,v.MAGIC+b"opaque")
            self.assertEqual(v._unseal(cid,"123",raw),"a"*64)
            self.assertEqual(native.call_args_list[0].args[1],native.call_args_list[1].args[1])
        self.assertNotEqual(v._entropy(cid,"123"),v._entropy(cid,"124"))
        self.assertNotEqual(v._entropy(cid,"123"),v._entropy(str(uuid4()),"123"))
        self.assertNotEqual(v.MAGIC,legacy.MAGIC)
        self.assertNotIn(v.ROLE,LOGIN_ROLES)
        self.assertEqual(len(LOGIN_ROLES),5)

    def test_bad_context_rejected_before_dpapi(self):
        cid=str(uuid4())
        with patch.object(v,"_dpapi") as native:
            for sid in ("0","01","18446744073709551616",1):
                with self.assertRaises(PermissionError):v._seal(cid,sid,"a"*64)
            for raw in (b"",v.MAGIC,legacy.MAGIC+b"x",v.MAGIC+b"x"*v.MAX_BLOB):
                with self.assertRaises(PermissionError):v._unseal(cid,"123",raw)
            with self.assertRaises(PortablePostgreSQLError):v._seal("bad","123","a"*64)
            native.assert_not_called()
        with patch.object(v,"_dpapi",return_value=b"not a credential"):
            with self.assertRaises(PermissionError):v._unseal(cid,"123",v.MAGIC+b"x")
        if os.name!="nt":
            with self.assertRaisesRegex(PortablePostgreSQLError,"WINDOWS_REQUIRED"):
                v._seal(cid,"123","a"*64)

    def test_approval_denied_before_sql_or_native(self):
        admin=Mock();guard=Mock()
        with patch.object(v,"_dpapi") as native:
            with self.assertRaises(PermissionError):v.provision_candidate(admin,str(uuid4()),custody=guard)
            self.assertEqual(admin.mock_calls,[])
            guard.assert_not_called();native.assert_not_called()

    def test_separate_candidate_role_never_normal_login(self):
        guard=Mock()
        for role,opts in ((v.ROLE,{}),(v.ROLE,{"maintenance_candidate":True,"database":"postgres"}),
                          ("nova10_data",{"maintenance_candidate":True}),
                          (v.ROLE,{"maintenance_candidate":1})):
            with self.assertRaises(PermissionError):_connect_fixed(5432,role,"a"*64,guard,**opts)
        guard.assert_not_called()
