# Dosya Yolu: REPO_ROOT/tools/test_roughtime.py
# Amac: RFC10049 v1 sentetik imza ve paket regresyonu
# Modul - Python QA
# Version: 0.1.0
# Aciklama: Urun akisi disinda; canli kabul veya zaman otoritesi degildir
# Bagimli Oldugu Katman: Test | Documentation

"""P0.53 offline, synthetic RFC 10049 fixtures; no network or clock writes."""
import hashlib
import importlib.util
import struct
import unittest
from unittest.mock import patch

from services import roughtime_wire as rt


def u32(v):
    return struct.pack("<I", v)


def u64(v):
    return struct.pack("<Q", v)


def digest(v):
    return hashlib.sha512(v).digest()[:32]


# Independently assembled one-tag and two-tag wire vectors.
class WireTests(unittest.TestCase):
    def test_canonical_known_bytes(self):
        body = bytes.fromhex("020000000400000056455200545950450100000000000000")
        self.assertEqual(rt.decode_message(body), {"VER": u32(1), "TYPE": u32(0)})
        self.assertEqual(rt.encode_message({"TYPE": u32(0), "VER": u32(1)}), body)
        self.assertEqual(rt.packet(body), b"ROUGHTIM" + u32(24) + body)

    def test_empty_path_allowed(self):
        body = u32(2) + u32(0) + b"PATHROOT" + b"x" * 32
        self.assertEqual(rt.decode_message(body), {"PATH": b"", "ROOT": b"x" * 32})

    def test_invalid_offsets(self):
        for offset in (1, 40, 0xFFFFFFFF):
            with self.subTest(offset=offset), self.assertRaisesRegex(rt.InvalidProof, "OFFSET"):
                rt.decode_message(u32(2) + u32(offset) + b"PATHROOT" + b"x" * 32)

    def test_duplicate_and_unsorted_tags(self):
        for tags in (b"PATHPATH", b"ROOTPATH"):
            with self.subTest(tags=tags), self.assertRaisesRegex(rt.InvalidProof, "TAG_ORDER"):
                rt.decode_message(u32(2) + u32(0) + tags)

    def test_invalid_tag_and_count(self):
        for body in (u32(0) + b"XXXX", u32(65) + b"XXXX", u32(1) + b"aBCD",
                     u32(1) + b"A\0B\0"):
            with self.subTest(body=body), self.assertRaises(rt.InvalidProof):
                rt.decode_message(body)

    def test_frame_length_and_magic(self):
        packet = rt.packet(rt.encode_message({"VER": u32(1)}))
        for broken in (packet[:-1], packet + b"1234", b"X" + packet[1:],
                       b"ROUGHTIM" + u32(0xFFFFFFFF) + packet[12:]):
            with self.subTest(broken=broken), self.assertRaises(rt.InvalidProof):
                rt.unpack_packet(broken)

    def test_request_randomness_and_exact_size(self):
        root = b"r" * 32
        a, b = rt.make_request(root), rt.make_request(root)
        self.assertEqual(len(a), 1036)
        values = rt.unpack_packet(a)
        self.assertEqual(values["SRV"], digest(b"\xff" + root))
        self.assertEqual(values["VER"], u32(1))
        self.assertEqual(values["TYPE"], u32(0))
        self.assertEqual(len(values["NONC"]), 32)
        self.assertNotEqual(values["NONC"], rt.unpack_packet(b)["NONC"])
        self.assertEqual(set(values["ZZZZ"]), {0})

    def test_interval_bounds_and_staleness(self):
        s = rt.SignedSample(1800000000, 3, 100.0, 102.0)
        with patch("time.time", side_effect=AssertionError("wall clock forbidden")):
            lower, upper = s.estimate_interval(112)
            self.assertLess(lower, 1800000007)
            self.assertGreater(upper, 1800000015)
            for now in (101, 703, float("nan"), float("inf")):
                with self.subTest(now=now), self.assertRaisesRegex(rt.InvalidProof, "STALE"):
                    s.estimate_interval(now)


@unittest.skipUnless(importlib.util.find_spec("cryptography"),
                     "QA crypto dependency unavailable; signed proof NOT_RUN")
class SignedProofTests(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        self.root = Ed25519PrivateKey.generate()
        self.delegated = Ed25519PrivateKey.generate()
        self.root_key = self.root.public_key().public_bytes_raw()
        self.request = rt.make_request(self.root_key)
        self.midpoint = 1800000000

    def fixture(self, *, signed=None, delegated=None, reply=None, path=b"", index=0,
                request=None, bad_delegation=False, bad_signature=False):
        request = self.request if request is None else request
        current = digest(b"\x00" + request)
        n = index
        for offset in range(0, len(path), 32):
            adjacent = path[offset:offset + 32]
            current = digest(b"\x01" + (adjacent + current if n % 2 else current + adjacent))
            n //= 2
        delegation = {"PUBK": self.delegated.public_key().public_bytes_raw(),
                      "MINT": u64(self.midpoint - 100), "MAXT": u64(self.midpoint + 100)}
        delegation.update(delegated or {})
        dele = rt.encode_message(delegation)
        cert_sig = self.root.sign(b"Roughtime v1 delegation signature\x00" + dele)
        if bad_delegation:
            cert_sig = bytes([cert_sig[0] ^ 1]) + cert_sig[1:]
        cert = rt.encode_message({"DELE": dele, "SIG": cert_sig})
        signed_msg = {"VER": u32(1), "VERS": u32(1), "MIDP": u64(self.midpoint),
                      "RADI": u32(3), "ROOT": current}
        signed_msg.update(signed or {})
        srep = rt.encode_message(signed_msg)
        sig = self.delegated.sign(b"Roughtime v1 response signature\x00" + srep)
        if bad_signature:
            sig = bytes([sig[0] ^ 1]) + sig[1:]
        message = {"NONC": rt.unpack_packet(request)["NONC"], "SIG": sig,
                   "TYPE": u32(1), "PATH": path, "INDX": u32(index),
                   "CERT": cert, "SREP": srep}
        message.update(reply or {})
        return rt.packet(rt.encode_message(message))

    def verify(self, response=None, *, request=None, root=None, sent=100, received=102):
        return rt.verify_response(self.request if request is None else request,
                                  self.fixture() if response is None else response,
                                  self.root_key if root is None else root,
                                  sent=sent, received=received)

    def test_valid_single_and_unknown_tag(self):
        with patch("time.time", side_effect=AssertionError("wall clock forbidden")):
            result = self.verify(self.fixture(reply={"ZZZZ": b"abcd"}))
            self.assertEqual((result.midpoint, result.radius), (self.midpoint, 3))

    def test_valid_merkle_path_both_directions(self):
        self.assertEqual(self.verify(self.fixture(path=b"a" * 32 + b"b" * 32,
                                                  index=1)).midpoint, self.midpoint)

    def test_invalid_signatures(self):
        for options in ({"bad_delegation": True}, {"bad_signature": True}):
            with self.subTest(options=options), self.assertRaisesRegex(rt.InvalidProof, "SIGNATURE"):
                self.verify(self.fixture(**options))

    def test_wrong_root_key(self):
        with self.assertRaisesRegex(rt.InvalidProof, "REQUEST_BINDING"):
            self.verify(root=b"x" * 32)

    def test_replay_against_new_random_request(self):
        with self.assertRaisesRegex(rt.InvalidProof, "NONCE_MISMATCH"):
            self.verify(self.fixture(), request=rt.make_request(self.root_key))

    def test_altered_full_request_same_nonce(self):
        original = rt.unpack_packet(self.request)
        original["ZZZZ"] = b"x" + original["ZZZZ"][1:]
        changed = rt.packet(rt.encode_message(original))
        with self.assertRaisesRegex(rt.InvalidProof, "MERKLE_ROOT"):
            self.verify(self.fixture(), request=changed)

    def test_nonce_mismatch(self):
        with self.assertRaisesRegex(rt.InvalidProof, "NONCE_MISMATCH"):
            self.verify(self.fixture(reply={"NONC": b"z" * 32}))

    def test_altered_srep_after_signature(self):
        response = rt.unpack_packet(self.fixture())
        srep = rt.decode_message(response["SREP"])
        srep["MIDP"] = u64(self.midpoint + 1)
        response["SREP"] = rt.encode_message(srep)
        with self.assertRaisesRegex(rt.InvalidProof, "SIGNATURE"):
            self.verify(rt.packet(rt.encode_message(response)))

    def test_expired_or_future_delegation(self):
        for limits in ({"MAXT": u64(self.midpoint - 1)},
                       {"MINT": u64(self.midpoint + 1)}):
            with self.subTest(limits=limits), self.assertRaisesRegex(rt.InvalidProof, "CERT_TIME"):
                self.verify(self.fixture(delegated=limits))

    def test_nonzero_leftover_index(self):
        with self.assertRaisesRegex(rt.InvalidProof, "MERKLE_ROOT"):
            self.verify(self.fixture(index=1))

    def test_invalid_path_size_or_root(self):
        with self.assertRaisesRegex(rt.InvalidProof, "MERKLE_PATH"):
            self.verify(self.fixture(reply={"PATH": b"x" * 4}))
        with self.assertRaisesRegex(rt.InvalidProof, "MERKLE_ROOT"):
            self.verify(self.fixture(signed={"ROOT": b"x" * 32}))

    def test_bad_versions(self):
        for signed in ({"VER": u32(2)}, {"VERS": u32(2)}, {"VERS": u32(1) + u32(1)},
                       {"VERS": u32(2) + u32(1)}):
            with self.subTest(signed=signed), self.assertRaises(rt.InvalidProof):
                self.verify(self.fixture(signed=signed))

    def test_bad_type_and_missing_tags(self):
        with self.assertRaisesRegex(rt.InvalidProof, "RESPONSE_TYPE"):
            self.verify(self.fixture(reply={"TYPE": u32(0)}))
        reply = rt.unpack_packet(self.fixture())
        del reply["CERT"]
        with self.assertRaisesRegex(rt.InvalidProof, "MISSING_TAG"):
            self.verify(rt.packet(rt.encode_message(reply)))

    def test_time_policy(self):
        for values in ({"MIDP": u64(0)}, {"MIDP": u64(2**64 - 1)}):
            with self.subTest(values=values), self.assertRaisesRegex(
                    rt.SignedPolicyDenied, "SIGNED_TIMESTAMP_POLICY"):
                self.verify(self.fixture(signed=values, delegated={"MINT": u64(0), "MAXT": u64(2**64 - 1)}))
        with self.assertRaisesRegex(rt.InvalidProof, "SIGNED_RADIUS_ZERO"):
            self.verify(self.fixture(signed={"RADI": u32(0)}))
        with self.assertRaisesRegex(rt.SignedPolicyDenied, "SIGNED_RADIUS_POLICY"):
            self.verify(self.fixture(signed={"RADI": u32(61)}))

    def test_grease_must_not_masquerade_as_authenticated_policy_failure(self):
        for values in ({"MIDP": u64(0)}, {"RADI": u32(61)}, {"RADI": u32(0)}):
            with self.subTest(values=values), self.assertRaisesRegex(rt.InvalidProof, "SIGNATURE_INVALID") as raised:
                self.verify(self.fixture(signed=values, bad_signature=True))
            self.assertNotIsInstance(raised.exception, rt.SignedPolicyDenied)

    def test_roundtrip_limits(self):
        for recv in (99, 108.001, float("nan"), float("inf")):
            with self.subTest(recv=recv), self.assertRaisesRegex(rt.InvalidProof, "ROUND_TRIP"):
                self.verify(received=recv)

    def test_amplification_rejected(self):
        large = self.fixture(reply={"ZZZZ": b"\0" * 1024})
        with self.assertRaisesRegex(rt.InvalidProof, "AMPLIFICATION"):
            self.verify(large)



class LiveHarnessTests(unittest.TestCase):
    def test_fixed_endpoints_and_keys(self):
        import base64
        from services import roughtime_transport as live
        self.assertEqual([x[0] for x in live.SOURCES], ["time.txryan.com", "rough.time.nl"])
        self.assertTrue(all(len(base64.b64decode(x[1], validate=True)) == 32 for x in live.SOURCES))

    def test_private_addresses_not_queried(self):
        import socket
        from services import roughtime_transport as live
        address = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 5319))
        with patch.object(socket, "getaddrinfo", return_value=[address]), self.assertRaises(OSError):
            live._public_stream_address("time.txryan.com")

    def test_public_address_selected_without_re_resolving(self):
        import socket
        from services import roughtime_transport as live
        private = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("10.0.0.1", 5319))
        public = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("149.56.214.17", 5319))
        with patch.object(socket, "getaddrinfo", return_value=[private, public]) as lookup:
            self.assertEqual(live._public_stream_address("time.txryan.com"), public[:3] + (public[4],))
            lookup.assert_called_once()

    def test_timeout_is_not_signed_verification(self):
        import subprocess
        from services import roughtime_transport as live
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("qa", 10)):
            result = live.run_probes()
        self.assertEqual([x["status"] for x in result["sources"]], ["UNAVAILABLE", "UNAVAILABLE"])
        self.assertEqual(result["full_rfc_measurement"], "NOT_RUN")
        self.assertFalse(result["product_time_authority"])


if __name__ == "__main__":
    unittest.main()
