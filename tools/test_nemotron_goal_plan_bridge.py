# Dosya Yolu: REPO_ROOT/tools/test_nemotron_goal_plan_bridge.py
# Amac: Nemotron goal bridge orchestration ve fail-closed sinir testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Sentetik provider ve policy callback; gercek runtime yok
# Bagimli Oldugu Katman: Test

import unittest
from unittest.mock import Mock, call

from services.goal_plan_contracts import GoalPlanRequest, GoalPlanStepRequest
from tools.aura_goal_proposal import AURA_CAPABILITY, AURA_RESOURCE
from tools.nemotron_goal_plan_bridge import (
    ERROR_APPROVAL, ERROR_DISABLED, ERROR_PROPOSAL, NemotronGoalPlanBridge,
)

ENDPOINT = "https://example.com/v1/chat/completions"


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.expected = GoalPlanRequest("goal", (GoalPlanStepRequest(
            AURA_CAPABILITY, AURA_RESOURCE, "{}"),))
        self.trace = Mock()
        self.trace.build.return_value.propose.return_value = self.expected
        self.bridge = NemotronGoalPlanBridge(self.trace.validate, self.trace.build)

    def prepare(self):
        return self.bridge.prepare("goal", approved_endpoint=ENDPOINT)

    def test_success_checks_authority_twice(self):
        self.assertEqual(self.prepare(), self.expected)
        self.assertEqual(self.trace.mock_calls, [call.validate(self.expected),
            call.build(ENDPOINT), call.build().propose("goal"), call.validate(self.expected)])

    def test_no_approval_no_callbacks(self):
        with self.assertRaisesRegex(PermissionError, ERROR_APPROVAL):
            self.bridge.prepare("goal", approved_endpoint="")
        self.assertEqual(self.trace.mock_calls, [])

    def test_invalid_goal_no_callbacks(self):
        with self.assertRaisesRegex(ValueError, ERROR_PROPOSAL):
            self.bridge.prepare(" ", approved_endpoint=ENDPOINT)
        self.assertEqual(self.trace.mock_calls, [])

    def test_preflight_denial_no_provider(self):
        self.trace.validate.side_effect = ValueError("GOAL_PLAN_AUTHORITY_BLOCKED")
        with self.assertRaisesRegex(ValueError, "GOAL_PLAN_AUTHORITY_BLOCKED"):
            self.prepare()
        self.trace.build.assert_not_called()

    def test_disabled_provider(self):
        self.trace.build.return_value = None
        with self.assertRaisesRegex(RuntimeError, ERROR_DISABLED):
            self.prepare()
        self.trace.validate.assert_called_once_with(self.expected)

    def test_changed_goal_or_capability_rejected(self):
        for result in (GoalPlanRequest("other", self.expected.steps),
                       GoalPlanRequest("goal", (GoalPlanStepRequest("shell.run", AURA_RESOURCE, "{}"),))):
            self.trace.reset_mock()
            self.trace.build.return_value.propose.return_value = result
            with self.assertRaisesRegex(ValueError, ERROR_PROPOSAL):
                self.prepare()
            self.trace.validate.assert_called_once_with(self.expected)

    def test_authority_revoked_during_inference(self):
        self.trace.validate.side_effect = [None, ValueError("GOAL_PLAN_AUTHORITY_BLOCKED")]
        with self.assertRaisesRegex(ValueError, "GOAL_PLAN_AUTHORITY_BLOCKED"):
            self.prepare()
        self.assertEqual(self.trace.validate.call_count, 2)

    def test_provider_failure_no_retry(self):
        self.trace.build.return_value.propose.side_effect = RuntimeError("transport")
        with self.assertRaisesRegex(RuntimeError, "transport"):
            self.prepare()
        self.trace.build.return_value.propose.assert_called_once_with("goal")
        self.trace.validate.assert_called_once_with(self.expected)


if __name__ == "__main__":
    unittest.main()
