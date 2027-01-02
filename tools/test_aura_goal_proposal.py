# Dosya Yolu: REPO_ROOT/tools/test_aura_goal_proposal.py
# Amac: AURA model proposal veri ve yetki siniri regresyonu
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Saf parser; model, ag, gercek AURA veya worker calistirilmaz
# Bagimli Oldugu Katman: Test

import json
import unittest

from services.goal_plan_contracts import GoalPlanRequest, GoalPlanStepRequest
from tools.aura_goal_proposal import (
    AURA_CAPABILITY, AURA_RESOURCE, ERROR_PROPOSAL, MAX_PROPOSAL_BYTES,
    decode_aura_goal_proposal,
)


class AuraGoalProposalTests(unittest.TestCase):
    def valid(self):
        return {"steps": [{"capability": AURA_CAPABILITY,
                           "resource": AURA_RESOURCE, "payload": {}}]}

    def reject(self, raw, goal_id="host-goal"):
        with self.assertRaisesRegex(ValueError, "^" + ERROR_PROPOSAL + "$"):
            decode_aura_goal_proposal(goal_id, raw)

    def test_valid_proposal_uses_host_goal(self):
        actual = decode_aura_goal_proposal("host-goal", json.dumps(self.valid()))
        self.assertEqual(actual, GoalPlanRequest(
            "host-goal", (GoalPlanStepRequest(AURA_CAPABILITY, AURA_RESOURCE, "{}"),)
        ))

    def test_goal_id_cannot_be_selected_by_model(self):
        proposal = self.valid()
        proposal["goal_id"] = "other"
        self.reject(json.dumps(proposal))

    def test_missing_host_goal(self):
        self.reject(json.dumps(self.valid()), " ")

    def test_no_authority_or_provider_metadata(self):
        for key, value in (("plugin_id", "anything"), ("risk_level", 0),
                           ("operation", "shell.run"), ("delivery_mode", "anything"),
                           ("authority_envelope_id", "fake")):
            with self.subTest(key=key):
                proposal = self.valid()
                proposal["steps"][0][key] = value
                self.reject(json.dumps(proposal))

    def test_capability_and_resource_are_fixed(self):
        for key, value in (("capability", "windows.capture"),
                           ("capability", "shell.run"),
                           ("resource", "aura:desktop:remote")):
            with self.subTest(key=key, value=value):
                proposal = self.valid()
                proposal["steps"][0][key] = value
                self.reject(json.dumps(proposal))

    def test_empty_object_payload_only(self):
        for value in (None, [], False, {"command": "anything"}, "{}"):
            with self.subTest(value=value):
                proposal = self.valid()
                proposal["steps"][0]["payload"] = value
                self.reject(json.dumps(proposal))

    def test_single_step_only(self):
        for steps in ([], self.valid()["steps"] * 2, None):
            with self.subTest(steps=steps):
                self.reject(json.dumps({"steps": steps}))

    def test_duplicate_members(self):
        self.reject('{"steps":[],"steps":' + json.dumps(self.valid()["steps"]) + '}')
        self.reject(json.dumps(self.valid()).replace('"payload": {}', '"payload": {}, "payload": {}'))

    def test_invalid_json_and_nonfinite(self):
        for raw in ("```json\n{}\n```", "null", "{", '{"steps": NaN}',
                    '{"steps":1e999}', b"{}", "[" * 1500 + "]" * 1500):
            with self.subTest(raw_type=type(raw).__name__):
                self.reject(raw)

    def test_bound_and_encoding(self):
        self.reject(" " * MAX_PROPOSAL_BYTES + json.dumps(self.valid()))
        self.reject('"' + "é" * (MAX_PROPOSAL_BYTES // 2) + '"')
        self.reject("\ud800")


if __name__ == "__main__":
    unittest.main()
