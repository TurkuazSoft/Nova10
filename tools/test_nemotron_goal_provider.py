# Dosya Yolu: REPO_ROOT/tools/test_nemotron_goal_provider.py
# Amac: Nemotron proposal transport ve yetki siniri kontrat testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik transport; gercek model veya Windows execution yok
# Bagimli Oldugu Katman: Test

import json
import unittest
from unittest.mock import Mock

from tools.aura_goal_proposal import AURA_CAPABILITY, AURA_RESOURCE, ERROR_PROPOSAL
from tools.nemotron_goal_provider import (
    ERROR_CONFIG, ERROR_RESPONSE, ERROR_TRANSPORT, MAX_COMPLETION_TOKENS,
    MAX_RESPONSE_BYTES, TIMEOUT_SECONDS, NemotronGoalProvider,
)

MODEL = "fixture-nemotron"


def reply():
    return {"model": MODEL, "choices": [{"finish_reason": "stop", "message": {
        "role": "assistant", "reasoning_content": "ignored",
        "content": json.dumps({"steps": [{"capability": AURA_CAPABILITY,
                                         "resource": AURA_RESOURCE, "payload": {}}]}),
    }}]}


class NemotronGoalProviderTests(unittest.TestCase):
    def setUp(self):
        self.transport = Mock(return_value=json.dumps(reply()))
        self.provider = NemotronGoalProvider(MODEL, self.transport)

    def test_valid_completion_and_host_only_goal(self):
        result = self.provider.propose("private-host-goal")
        self.assertEqual(result.goal_id, "private-host-goal")
        self.assertEqual(result.steps[0].capability, AURA_CAPABILITY)
        self.assertEqual(result.steps[0].resource, AURA_RESOURCE)
        self.assertEqual(result.steps[0].payload_json, "{}")
        self.transport.assert_called_once()
        request = self.transport.call_args.args[0]
        self.assertNotIn("private-host-goal", json.dumps(request))
        self.assertNotIn("tools", request)
        self.assertEqual(request["model"], MODEL)
        self.assertFalse(request["stream"])
        self.assertEqual(request["max_tokens"], MAX_COMPLETION_TOKENS)
        self.assertEqual(self.transport.call_args.kwargs, {
            "timeout_seconds": TIMEOUT_SECONDS, "max_response_bytes": MAX_RESPONSE_BYTES})

    def test_invalid_configuration_and_goal_do_not_call(self):
        for model in (None, "", " spaced ", "x" * 257):
            with self.subTest(model=model), self.assertRaisesRegex(ValueError, ERROR_CONFIG):
                NemotronGoalProvider(model, self.transport)
        with self.assertRaisesRegex(ValueError, ERROR_CONFIG):
            self.provider.propose(" ")
        self.transport.assert_not_called()

    def test_transport_failure_is_sanitized_and_not_retried(self):
        self.transport.side_effect = TimeoutError("private-token")
        with self.assertRaisesRegex(RuntimeError, "^" + ERROR_TRANSPORT + "$"):
            self.provider.propose("host")
        self.transport.assert_called_once()

    def test_bad_envelope(self):
        for raw in (None, "{", "{}", '"' + "x" * MAX_RESPONSE_BYTES + '"',
                    '"' + "é" * MAX_RESPONSE_BYTES + '"',
                    '{"model":"wrong","model":"fixture-nemotron"}', "\ud800"):
            with self.subTest(raw_type=type(raw).__name__):
                self.transport.return_value = raw
                with self.assertRaisesRegex(ValueError, ERROR_RESPONSE):
                    self.provider.propose("host")

    def test_wrong_model_or_choice_count(self):
        for change in ({"model": "other"}, {"choices": []},
                       {"choices": reply()["choices"] * 2}, {"error": {}}):
            self.transport.return_value = json.dumps({**reply(), **change})
            with self.assertRaisesRegex(ValueError, ERROR_RESPONSE):
                self.provider.propose("host")

    def test_truncation_and_non_text_actions(self):
        for change in ({"finish_reason": "length"}, {"finish_reason": "tool_calls"}):
            value = reply()
            value["choices"][0].update(change)
            self.transport.return_value = json.dumps(value)
            with self.assertRaisesRegex(ValueError, ERROR_RESPONSE):
                self.provider.propose("host")
        for change in ({"tool_calls": [{}]}, {"function_call": {}}, {"refusal": "no"},
                       {"role": "tool"}, {"content": None}):
            value = reply()
            value["choices"][0]["message"].update(change)
            self.transport.return_value = json.dumps(value)
            with self.assertRaisesRegex(ValueError, ERROR_RESPONSE):
                self.provider.propose("host")

    def test_model_cannot_supply_authority(self):
        value = reply()
        value["choices"][0]["message"]["content"] = json.dumps({
            "steps": [{"capability": AURA_CAPABILITY, "resource": AURA_RESOURCE,
                       "payload": {}, "authority_envelope_id": "forged"}]})
        self.transport.return_value = json.dumps(value)
        with self.assertRaisesRegex(ValueError, ERROR_PROPOSAL):
            self.provider.propose("host")


if __name__ == "__main__":
    unittest.main()
