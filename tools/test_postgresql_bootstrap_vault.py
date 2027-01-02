# Dosya Yolu: REPO_ROOT/tools/test_postgresql_bootstrap_vault.py
# Amac: Host-only Windows bootstrap credential format and binding.
# Modul - Python Test | BURAK DEV STANDARD
import os
import unittest
from unittest.mock import patch
import uuid

from tools.portable_postgresql import PortablePostgreSQLError
from tools.postgresql_bootstrap_vault import seal_bootstrap, unseal_bootstrap, MAGIC, MAX_BLOB


class BootstrapVaultTests(unittest.TestCase):
    def test_bindings_and_bounds_before_native_call(self):
        ident=str(uuid.uuid4())
        with patch("tools.postgresql_bootstrap_vault._dpapi") as native:
            for args in (("bad","nova10_bootstrap","a"*64),
                         (ident,"postgres","a"*64),
                         (ident,"nova10_bootstrap","short")):
                with self.assertRaises(PortablePostgreSQLError):
                    seal_bootstrap(*args)
            for raw in (b"",MAGIC,MAGIC+b"x"*MAX_BLOB):
                with self.assertRaises(PortablePostgreSQLError):
                    unseal_bootstrap(ident,"nova10_bootstrap",raw)
            native.assert_not_called()

    def test_native_binding_and_no_cleartext_fallback(self):
        ident=str(uuid.uuid4())
        role="nova10_bootstrap"
        password="a"*64
        with patch("tools.postgresql_bootstrap_vault._dpapi",side_effect=[b"ciphertext",password.encode()]) as native:
            sealed=seal_bootstrap(ident,role,password)
            self.assertEqual(sealed,MAGIC+b"ciphertext")
            self.assertEqual(unseal_bootstrap(ident,role,sealed),password)
            self.assertEqual(native.call_args_list[0].args[1],native.call_args_list[1].args[1])
            self.assertIn(ident.encode(),native.call_args_list[0].args[1])
            self.assertEqual(native.call_args_list[0].kwargs,{"protect":True})
            self.assertEqual(native.call_args_list[1].kwargs,{"protect":False})
        if os.name!="nt":
            with self.assertRaisesRegex(PortablePostgreSQLError,"WINDOWS_REQUIRED"):
                seal_bootstrap(ident,role,password)

    def test_native_unseal_failure_or_invalid_payload_stays_closed(self):
        ident=str(uuid.uuid4())
        for result in (PortablePostgreSQLError("PG_VAULT_PROTECTION"),b"not hex"):
            with patch("tools.postgresql_bootstrap_vault._dpapi",side_effect=[result]):
                with self.assertRaises(PortablePostgreSQLError):
                    unseal_bootstrap(ident,"nova10_bootstrap",MAGIC+b"cipher")
