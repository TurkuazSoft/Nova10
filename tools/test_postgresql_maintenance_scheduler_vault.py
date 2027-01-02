# Dosya Yolu: REPO_ROOT/tools/test_postgresql_maintenance_scheduler_vault.py
# Amac: Gözcü ayrı kasa, rol ve kapalı başlangıç testleri
# Modul - Python Test | Version: 0.1.0
import unittest
from unittest.mock import Mock,patch
from uuid import uuid4
from tools import postgresql_maintenance_scheduler_vault as v,postgresql_maintenance_role_vault as h
from tools.postgresql_workspace_host import _connect_fixed
from repositories.postgresql_product_identity import LOGIN_ROLES

class SchedulerVaultTests(unittest.TestCase):
    def test_separate_native_domain(self):
        cid=str(uuid4())
        with patch.object(h,"_dpapi",side_effect=[b"opaque",b"b"*64]) as native:
            raw=v._seal(cid,"123","b"*64)
            self.assertEqual(raw,v.MAGIC+b"opaque")
            self.assertEqual(v._unseal(cid,"123",raw),"b"*64)
            self.assertEqual(native.call_args_list[0].args[1],native.call_args_list[1].args[1])
        self.assertNotEqual(v._entropy(cid,"123"),h._entropy(cid,"123"))
        self.assertNotEqual(v.MAGIC,h.MAGIC)
        self.assertNotIn(v.ROLE,LOGIN_ROLES)
        self.assertNotEqual(v.ROLE,h.ROLE)

    def test_wrong_domain_and_unapproved_refused_before_sql(self):
        cid=str(uuid4());admin=Mock();guard=Mock()
        with patch.object(h,"_dpapi") as native:
            with self.assertRaises(PermissionError):v._unseal(cid,"123",h.MAGIC+b"x")
            with self.assertRaises(PermissionError):v.provision_candidate(admin,cid,custody=guard)
            with self.assertRaises(PermissionError):v.open_foreground_password(admin,cid,custody=guard)
            native.assert_not_called();guard.assert_not_called()
            self.assertEqual(admin.mock_calls,[])

    def test_no_normal_login_or_role_mixing(self):
        guard=Mock()
        for role,opts in ((v.ROLE,{}),(v.ROLE,{"maintenance_candidate":True}),
                          (h.ROLE,{"scheduler_candidate":True}),
                          (v.ROLE,{"scheduler_candidate":True,"maintenance_candidate":True}),
                          (v.ROLE,{"scheduler_candidate":True,"database":"postgres"}),
                          ("nova10_data",{"scheduler_candidate":True})):
            with self.assertRaises(PermissionError):_connect_fixed(5432,role,"a"*64,guard,**opts)
        guard.assert_not_called()
