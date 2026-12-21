# Dosya Yolu: REPO_ROOT/scripts/test_project_memory_operator.py
# Amac: Operator hafiza cikti ve yetki siniri testleri
# Modul - Python Test
# Version: 0.1.0
# Aciklama: Gecici SQLite ve sentetik host; mevcut view semasi
# Bagimli Oldugu Katman: Test | Adapter

import json
import unittest
from dataclasses import replace
from unittest.mock import Mock

import test_project_memory_management as fixtures
from project_memory import Evidence, MemoryConflict
from project_memory_management import Operation
from project_memory_operator import MemoryCommand, MemoryOperatorAdapter, MemoryQuery


class ContractView:
    """Minimal fixture for the existing operator view's JSON envelope."""
    def render(self, result):
        return {'ok': True, 'command': result.command.value, 'data': result.data}

    def render_failure(self, error_code):
        return {'ok': False, 'error_code': error_code}


class OperatorTests(unittest.TestCase):
    def setUp(self):
        fixtures.ManagementTests.setUp(self)
        self.service = fixtures.ManagementTests.service(self)
        self.adapter = MemoryOperatorAdapter(self.service, ContractView())

    def run_query(self, command, rid=None, *, source=None, **kwargs):
        return self.adapter.execute(self.scope, MemoryQuery(command, rid, **kwargs),
                                    source_scope=source)

    def test_list_metadata_page_and_json(self):
        out = self.run_query(MemoryCommand.LIST, limit=1, evidence=Evidence.UNVERIFIED)
        self.assertEqual(set(out), {'ok', 'command', 'data'})
        self.assertEqual(out['command'], 'memory-list')
        self.assertEqual(out['data']['rows'][0]['record_id'], self.b.record_id)
        self.assertIsNone(out['data']['next_cursor'])
        self.assertNotIn(self.b.draft.text, json.dumps(out))
        self.assertNotIn('source', out['data']['rows'][0])
        self.assertEqual(json.loads(json.dumps(out)), out)

    def test_detail_requires_own_authorization(self):
        self.auth.side_effect = lambda scope, op, rid: op == Operation.LIST
        self.assertTrue(self.run_query(MemoryCommand.LIST)['ok'])
        self.assertEqual(self.run_query(MemoryCommand.DETAIL, self.a.record_id),
                         {'ok': False, 'error_code': 'PROJECT_MEMORY_OPERATOR_DENIED'})
        self.auth.side_effect = None
        out = self.run_query(MemoryCommand.DETAIL, self.a.record_id)
        self.assertEqual(out['data']['text'], self.a.draft.text)
        self.assertEqual(out['data']['source'], self.a.draft.source)

    def test_cross_project_and_disabled(self):
        self.assertEqual(self.run_query(MemoryCommand.DETAIL, self.other.record_id),
                         {'ok': False, 'error_code': 'PROJECT_MEMORY_NOT_FOUND'})
        self.adapter = MemoryOperatorAdapter(fixtures.ManagementTests.service(self, False), ContractView())
        self.assertEqual(self.run_query(MemoryCommand.LIST)['error_code'],
                         'PROJECT_MEMORY_OPERATOR_DENIED')

    def test_review_list_and_detail_read_only(self):
        out = self.run_query(MemoryCommand.REVIEW_LIST, source=self.review_scope)
        self.assertEqual(out['data']['rows'][0]['state'], 'pending')
        self.assertNotIn('text', out['data']['rows'][0])
        self.assertNotIn('digest', out['data']['rows'][0])
        out = self.run_query(MemoryCommand.REVIEW_DETAIL, self.proposal.record_id,
                             source=self.review_scope)
        self.assertEqual(out['data']['text'], self.proposal.text)
        self.assertIsNone(self.repo.get('project-a', self.proposal.record_id))
        self.review_approval.assert_not_called()
        self.approve.assert_not_called()
        self.storage.assert_not_called()

    def test_review_scope_owned_by_host(self):
        for source in (None, replace(self.review_scope, request_id='other')):
            self.assertEqual(self.run_query(MemoryCommand.REVIEW_LIST, source=source),
                             {'ok': False, 'error_code': 'PROJECT_MEMORY_OPERATOR_DENIED'})

    def test_reject_unknown_command_and_ambiguous_arguments(self):
        invalid = [MemoryQuery('memory-forget', self.a.record_id),
                   MemoryQuery('memory-list'), MemoryQuery(MemoryCommand.LIST, self.a.record_id),
                   MemoryQuery(MemoryCommand.LIST, limit=True),
                   MemoryQuery(MemoryCommand.DETAIL, self.a.record_id, limit=1),
                   MemoryQuery(MemoryCommand.DETAIL)]
        for query in invalid:
            with self.subTest(query=query):
                self.assertEqual(self.adapter.execute(self.scope, query),
                                 {'ok': False, 'error_code': 'PROJECT_MEMORY_OPERATOR_INVALID'})
        self.assertEqual(self.memory.recall(self.a.record_id), self.a)

    def test_error_redaction(self):
        for exc, code in [(MemoryConflict('PRIVATE'), 'STALE'),
                          (ValueError('PRIVATE'), 'INVALID'),
                          (RuntimeError('PRIVATE'), 'FAILED')]:
            with self.subTest(code=code):
                service = Mock()
                service.list_records.side_effect = exc
                adapter = MemoryOperatorAdapter(service, ContractView())
                self.assertEqual(adapter.execute(self.scope, MemoryQuery(MemoryCommand.LIST)),
                                 {'ok': False, 'error_code': 'PROJECT_MEMORY_OPERATOR_' + code})


if __name__ == '__main__':
    unittest.main()
