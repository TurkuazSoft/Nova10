# Dosya Yolu: REPO_ROOT/tools/test_roughtime_chain.py
# Amac: RFC10049 iki tur, zincir, UDP ve zaman siniri regresyonu
# Modul - Python QA
# Version: 0.1.0
# Aciklama: Sentetik imzalar; ag veya urun calistirma yok
# Bagimli Oldugu Katman: Test

import errno
import hashlib
import importlib.util
import json
import socket
import subprocess
import unittest
from unittest.mock import patch

from tools import test_roughtime as proof
from tools import verify_roughtime as rt
from tools import verify_roughtime_chain as chain
from tools import verify_roughtime_live as live


class Clock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


@unittest.skipUnless(importlib.util.find_spec("cryptography"),
                     "QA crypto dependency unavailable; signed proof NOT_RUN")
class ChainProofTests(unittest.TestCase):
    def setUp(self):
        self.servers = {}
        for index, host in enumerate(("alpha.example", "beta.example", "gamma.example")):
            fixture = proof.SignedProofTests()
            fixture.setUp()
            p = chain.Provider(host, fixture.root_key, "udp" if index == 2 else "tcp")
            self.servers[p] = fixture
        self.providers = tuple(self.servers)
        self.order = (self.providers[2], self.providers[0], self.providers[1])
        self.clock = Clock()
        self.counter = 0
        self.calls = []
        self.responses = []
        self.midpoints = [1800000000] * 6
        self.radii = [3] * 6
        self.latency = 0.2

    def randbytes(self, n):
        self.assertEqual(n, 32)
        self.counter += 1
        return bytes([self.counter]) * 32

    def exchange(self, provider, request, timeout):
        self.assertLessEqual(timeout, rt.MAX_RTT)
        self.assertGreater(timeout, 0)
        self.calls.append((provider, request, timeout))
        number = len(self.calls) - 1
        fixture = self.servers[provider]
        reply = fixture.fixture(request=request, signed={"MIDP": proof.u64(self.midpoints[number]),
                                                         "RADI": proof.u32(self.radii[number])})
        self.responses.append(reply)
        self.clock.advance(self.latency)
        return reply

    def measure(self, exchange=None, **overrides):
        args = {"monotonic": self.clock, "randbytes": self.randbytes,
                "select_order": lambda _: self.order}
        args.update(overrides)
        return chain.measure_chain(self.providers, self.exchange if exchange is None else exchange, **args)

    def test_six_cryptographic_proofs_random_links_and_same_order(self):
        with patch("time.time", side_effect=AssertionError("wall clock forbidden")):
            result = self.measure()
            envelope, common = result.intervals(result.completed)
        self.assertEqual([a.provider for a in result.assertions], list(self.order * 2))
        self.assertEqual([p for p, _, _ in self.calls], list(self.order * 2))
        self.assertEqual(len(self.responses), 6)
        for i, (_, request, _) in enumerate(self.calls):
            random_value = bytes([i + 1]) * 32
            expected = (random_value if i == 0 else
                        hashlib.sha512(self.responses[i - 1] + random_value).digest()[:32])
            self.assertEqual(rt.unpack_packet(request)["NONC"], expected)
        self.assertIsNotNone(common)
        self.assertLessEqual(envelope[0], common[0])
        self.assertGreaterEqual(envelope[1], common[1])

    def test_same_signer_second_round_replay_rejected(self):
        def replay(provider, request, timeout):
            if len(self.calls) == 3:
                self.clock.advance(.1)
                return self.responses[0]
            return self.exchange(provider, request, timeout)
        with self.assertRaises(chain.MeasurementError) as raised:
            self.measure(replay)
        self.assertEqual((raised.exception.status, raised.exception.code),
                         ("INVALID_PROOF", "NONCE_MISMATCH"))
        self.assertEqual(len(raised.exception.assertions), 3)

    def test_unlinked_signed_reply_rejected(self):
        def unlinked(provider, request, timeout):
            if len(self.calls) == 1:
                self.clock.advance(.1)
                foreign_request = rt.make_request(provider.key, nonce=b"x" * 32)
                return self.servers[provider].fixture(request=foreign_request)
            return self.exchange(provider, request, timeout)
        with self.assertRaisesRegex(chain.MeasurementError, "NONCE_MISMATCH"):
            self.measure(unlinked)
        self.assertEqual(len(self.calls), 1)

    def test_invalid_signature_fails_before_next_request(self):
        def invalid(provider, request, timeout):
            self.clock.advance(.1)
            return self.servers[provider].fixture(request=request, bad_signature=True)
        with self.assertRaises(chain.MeasurementError) as raised:
            self.measure(invalid)
        self.assertEqual(raised.exception.status, "INVALID_PROOF")
        self.assertFalse(raised.exception.assertions)

    def test_nonadjacent_causal_violation_despite_adjacent_overlap(self):
        self.midpoints = [1800000010, 1800000005, 1800000000,
                          1800000005, 1800000010, 1800000010]
        self.radii = [1, 20, 1, 20, 1, 1]
        with self.assertRaises(chain.MeasurementError) as raised:
            self.measure()
        self.assertEqual(raised.exception.status, "CAUSAL_INCONSISTENCY")
        self.assertEqual(len(raised.exception.assertions), 6)
        self.assertEqual(len(self.calls), 6)

    def test_causal_pass_does_not_claim_common_clock(self):
        # All times advance, so causality alone doesn't establish a shared
        # estimate. The diagnostic overlap must remain absent.
        self.midpoints = [1800000000 + 10 * i for i in range(6)]
        self.radii = [1] * 6
        result = self.measure()
        _, common = result.intervals(result.completed)
        self.assertIsNone(common)

    def test_union_not_overconfident_intersection(self):
        self.radii = [10, 1, 3, 10, 1, 3]
        result = self.measure()
        envelope, common = result.intervals(result.completed)
        self.assertGreaterEqual(envelope[1] - envelope[0], 20)
        self.assertLess(common[1] - common[0], 5)
        with self.assertRaisesRegex(rt.InvalidProof, "STALE"):
            result.intervals(result.completed + rt.MAX_AGE + 1)

    def test_authenticated_policy_failure_is_not_invalid_signature_or_pass(self):
        self.radii[0] = 61
        with self.assertRaises(chain.MeasurementError) as raised:
            self.measure()
        self.assertEqual(raised.exception.status, "SIGNED_POLICY_DENIED")
        self.assertEqual(raised.exception.code, "SIGNED_RADIUS_POLICY")
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(raised.exception.assertions)

    def test_provider_unavailable_distinct_from_invalid(self):
        called = []
        def unavailable(provider, request, timeout):
            called.append(provider)
            raise chain.DeliveryUnavailable("WORKER_DEADLINE")
        with self.assertRaises(chain.MeasurementError) as raised:
            self.measure(unavailable)
        self.assertEqual(raised.exception.status, "UNAVAILABLE")
        self.assertEqual(raised.exception.provider, self.order[0])
        self.assertEqual(len(called), 1)

    def test_per_request_deadline_includes_exchange(self):
        self.latency = rt.MAX_RTT + .1
        with self.assertRaises(chain.MeasurementError) as raised:
            self.measure()
        self.assertEqual(raised.exception.status, "UNAVAILABLE")
        self.assertEqual(raised.exception.code, "CHAIN_DEADLINE")
        self.assertEqual(len(self.calls), 1)

    def test_total_deadline_limits_last_exchange(self):
        with patch.object(chain, "MAX_TOTAL", .5):
            with self.assertRaises(chain.MeasurementError) as raised:
                self.measure()
        self.assertEqual(raised.exception.code, "CHAIN_DEADLINE")
        self.assertEqual(len(raised.exception.assertions), 2)
        self.assertEqual(len(self.calls), 3)
        self.assertLess(self.calls[-1][2], self.latency)

    def test_nonce_random_reuse_denied_before_transmission(self):
        with self.assertRaisesRegex(chain.MeasurementError, "NONCE_REUSE"):
            self.measure(randbytes=lambda _: b"r" * 32)
        self.assertEqual(len(self.calls), 1)

    def test_bad_entropy_and_clock(self):
        with self.assertRaisesRegex(chain.MeasurementError, "NONCE_LENGTH"):
            self.measure(randbytes=lambda _: b"short")
        with self.assertRaisesRegex(chain.MeasurementError, "MONOTONIC_CLOCK"):
            self.measure(monotonic=lambda: float("nan"))
        self.assertFalse(self.calls)


class ConfigurationTests(unittest.TestCase):
    def test_three_unique_hosts_and_keys_required(self):
        p = tuple(chain.Provider(f"p{i}", bytes([i]) * 32, "tcp") for i in range(3))
        invalid = (p[:2], (p[0], p[0], p[2]),
                   (p[0], chain.Provider("other", p[0].key, "udp"), p[2]),
                   (p[0], chain.Provider("other", b"short", "udp"), p[2]),
                   (p[0], chain.Provider("other", b"x" * 32, "http"), p[2]))
        for values in invalid:
            with self.subTest(values=values), self.assertRaisesRegex(chain.MeasurementError, "CONFIGURATION"):
                chain.measure_chain(values, lambda *_: self.fail("no network"))
        with self.assertRaisesRegex(chain.MeasurementError, "PROVIDER_ORDER"):
            chain.measure_chain(p, lambda *_: self.fail("no network"),
                                select_order=lambda _: (p[0], p[0], p[1]))

    def test_exact_fixed_source_inventory(self):
        self.assertEqual([(p.host, p.transport) for p in live.CHAIN_SOURCES],
                         [("time.txryan.com", "tcp"), ("rough.time.nl", "tcp"),
                          ("roughtime.sturdystatistics.com", "udp")])
        self.assertEqual(len({p.key for p in live.CHAIN_SOURCES}), 3)
        self.assertTrue(all(len(p.key) == 32 for p in live.CHAIN_SOURCES))

    def test_udp_public_only_and_one_address(self):
        private = (socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", ("10.0.0.1", 5319))
        ipv6 = (socket.AF_INET6, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", ("2606:4700::1", 5319, 0, 0))
        ipv4 = (socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, "", ("149.56.214.17", 5319))
        with patch.object(socket, "getaddrinfo", return_value=[private]), self.assertRaises(OSError):
            live._public_datagram_address("roughtime.sturdystatistics.com")
        with patch.object(socket, "getaddrinfo", return_value=[private, ipv6, ipv4]) as lookup:
            self.assertEqual(live._public_datagram_address("roughtime.sturdystatistics.com"),
                             ipv4[:3] + (ipv4[4],))
            lookup.assert_called_once_with("roughtime.sturdystatistics.com", 5319,
                                           type=socket.SOCK_DGRAM, proto=socket.IPPROTO_UDP)

    def test_connected_single_datagram_exact_framing(self):
        provider = live.CHAIN_SOURCES[2]
        request = rt.make_request(provider.key)
        response = rt.packet(rt.encode_message({"TYPE": proof.u32(1)}))
        from unittest.mock import MagicMock
        sock = MagicMock()
        sock.__enter__.return_value = sock
        sock.send.return_value = len(request)
        sock.recv.return_value = response
        address = (socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP, ("149.56.214.17", 5319))
        with patch.object(live, "_public_datagram_address", return_value=address), patch.object(
                socket, "socket", return_value=sock):
            self.assertEqual(live._exchange_packet(provider, request), response)
            sock.connect.assert_called_once_with(address[3])
            sock.send.assert_called_once_with(request)
            sock.recv.assert_called_once_with(len(request) + 1)
            sock.recv.return_value = response + b"extra"
            with self.assertRaisesRegex(rt.InvalidProof, "PACKET_LENGTH"):
                live._exchange_packet(provider, request)
            sock.recv.return_value = b"x" * (len(request) + 1)
            with self.assertRaisesRegex(rt.InvalidProof, "DATAGRAM_OVERSIZE"):
                live._exchange_packet(provider, request)
            sock.recv.side_effect = OSError(errno.EMSGSIZE, "large")
            with self.assertRaisesRegex(rt.InvalidProof, "DATAGRAM_OVERSIZE"):
                live._exchange_packet(provider, request)

    def test_worker_uses_private_pipes_and_timeout(self):
        provider = live.CHAIN_SOURCES[0]
        request = rt.make_request(provider.key)
        response = rt.packet(rt.encode_message({"TYPE": proof.u32(1)}))
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, stdout=b"OK:" + response, stderr=b"")) as run:
            self.assertEqual(live._child_exchange(provider, request, 1.5), response)
            self.assertEqual(run.call_args.kwargs["input"], request)
            self.assertEqual(run.call_args.kwargs["timeout"], 1.5)
            self.assertNotIn(request, run.call_args.args[0])
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("qa", 1)):
            with self.assertRaisesRegex(chain.DeliveryUnavailable, "WORKER_DEADLINE"):
                live._child_exchange(provider, request, 1.0)
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, stdout=b"INVALID:raw untrusted text", stderr=b"")):
            with self.assertRaisesRegex(RuntimeError, "CHAIN_WORKER_RESULT"):
                live._child_exchange(provider, request, 1.0)

    def test_worker_rejects_noncanonical_request_without_socket(self):
        provider = live.CHAIN_SOURCES[0]
        packet = rt.make_request(live.CHAIN_SOURCES[1].key)
        with patch.object(live, "_exchange_packet", side_effect=AssertionError("no network")):
            self.assertEqual(live._worker_exchange(0, packet), b"INVALID:REQUEST_BINDING")
            exact = rt.make_request(provider.key)
        with patch.object(live, "_exchange_packet", return_value=b"probe") as exchange:
            self.assertEqual(live._worker_exchange(0, exact), b"OK:probe")
            exchange.assert_called_once_with(provider, exact)

    def test_sanitized_receipt_and_no_authority(self):
        rows = tuple(chain.Assertion(p, rt.SignedSample(1800000000, 3, 100, 101))
                     for p in live.CHAIN_SOURCES * 2)
        measurement = chain.Measurement(rows, 101)
        with patch.object(chain, "measure_chain", return_value=measurement):
            receipt = live.run_chain()
        self.assertEqual(receipt["full_rfc_measurement"], "PASS")
        self.assertEqual(receipt["causal_pairs"], 15)
        self.assertEqual(receipt["chain_links"], 5)
        self.assertFalse(receipt["product_time_authority"])
        self.assertFalse(receipt["raw_proof_logged"])
        self.assertNotIn("1800000000", json.dumps(receipt))
        with patch.object(chain, "measure_chain", side_effect=chain.MeasurementError(
                "UNAVAILABLE", "WORKER_DEADLINE", rows[:1], live.CHAIN_SOURCES[1])):
            failed = live.run_chain()
        self.assertEqual(failed["full_rfc_measurement"], "UNAVAILABLE")
        self.assertEqual(failed["estimate_overlap"], "NOT_RUN")
        self.assertEqual(len(failed["assertions"]), 1)


if __name__ == "__main__":
    unittest.main()
