# Dosya Yolu: REPO_ROOT/tools/test_postgresql_role_vault.py
# Amac: Ürün rol kasası sabit bağlam ve hata sözleşmesi.
# Modul - Python Test | BURAK DEV STANDARD
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from tools import postgresql_role_vault as vault
from tools.portable_postgresql import PortablePostgreSQLError

class RoleVaultTests(unittest.TestCase):
    def test_fixed_domain_and_role(self):
        cid=str(uuid4())
        with patch.object(vault,"_dpapi",side_effect=[b"cipher",b"a"*64]) as native:
            sealed=vault.seal_role(cid,"123","nova10_data","a"*64)
            self.assertEqual(vault.unseal_role(cid,"123","nova10_data",sealed),"a"*64)
            entropy=native.call_args_list[0].args[1]
            self.assertEqual(entropy,native.call_args_list[1].args[1])
            self.assertIn(b"pg-role/v1/",entropy)
            self.assertNotEqual(entropy,vault._entropy(cid,"124","nova10_data"))
            self.assertNotEqual(entropy,vault._entropy(cid,"123","nova10_restore"))
            self.assertNotEqual(entropy,vault._entropy(str(uuid4()),"123","nova10_data"))
            self.assertEqual(sealed,vault.MAGIC+b"cipher")
    def test_bad_context_and_cipher_before_native(self):
        cid=str(uuid4())
        with patch.object(vault,"_dpapi") as native:
            for sysid,role in (("0","nova10_data"),("18446744073709551616","nova10_data"),
                               ("123","nova10_bootstrap"),("123","postgres")):
                with self.assertRaises(PermissionError):
                    vault.seal_role(cid,sysid,role,"a"*64)
            for raw in (b"",vault.MAGIC,vault.MAGIC+b"x"*vault.MAX_BLOB):
                with self.assertRaises(PermissionError):
                    vault.unseal_role(cid,"123","nova10_data",raw)
            native.assert_not_called()
    def test_no_plaintext_fallback(self):
        cid=str(uuid4())
        with patch.object(vault,"_dpapi",return_value=b"not a role password"):
            with self.assertRaises(PermissionError):
                vault.unseal_role(cid,"123","nova10_data",vault.MAGIC+b"cipher")
        if os.name!="nt":
            with self.assertRaisesRegex(PortablePostgreSQLError,"WINDOWS_REQUIRED"):
                vault.seal_role(cid,"123","nova10_data","a"*64)
