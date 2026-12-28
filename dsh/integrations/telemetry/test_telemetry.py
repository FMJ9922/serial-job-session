import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sjs_telemetry as t


class Observations(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, SJS_TELEMETRY='1'))
        self.task = dict(status='doing', started_at=t.now(), attempt=0, contract_version=2)
        self.state = dict(revision=12, config={'instance_id': 'fixture'}, tasks={'a': self.task})
        self.dir = t.folder(self.root, 'fixture')

    def test_isolated_pair_no_control_writes(self):
        with t.activity(self.root, self.state, 'a', 'compile') as outcome:
            outcome.update(result='success', exit_code=0, secret='never exported')
        lines = next(self.dir.glob('*.jsonl')).read_text(encoding='utf8').splitlines()
        start, end = map(json.loads, lines)
        self.assertEqual(start['event_id'], end['event_id'])
        self.assertNotIn('finished_at', start)
        self.assertEqual(end['exit_code'], 0)
        self.assertNotIn('secret', end)
        self.assertEqual(len(end['epoch']), 64)
        self.assertEqual(list(self.root.iterdir()), [self.root / '.serial-job-session'])

    def test_disabled_failed_and_stopped_do_not_interfere(self):
        with patch.dict(os.environ, SJS_TELEMETRY='0'):
            with t.activity(self.root, self.state, 'a', 'compile'):
                pass
        self.assertFalse(self.dir.exists())
        with patch.object(Path, 'open', side_effect=PermissionError):
            with self.assertRaisesRegex(RuntimeError, 'tool failed'):
                with t.activity(self.root, self.state, 'a', 'compile'):
                    raise RuntimeError('tool failed')
        self.task['resource_yield'] = {'seq': 15}
        with t.activity(self.root, self.state, 'a', 'compile'):
            pass
        self.assertFalse(list(self.dir.glob('*.jsonl')))

    def test_host_fields_retention_and_path_boundary(self):
        self.task['resource_epoch'] = 'new'
        binding = t.binding(self.state, 'a')
        self.assertEqual(binding['epoch'], 'new')
        self.assertTrue(t.record(self.root, binding, event_id='turn-1', kind='agent', name='worker',
                        started_at=t.now(), finished_at=t.now(), model='fixture', tokens=50, result='success'))
        old = self.dir/'activity-2000-01-01-1.jsonl'
        old.touch()
        other = self.dir/'private.jsonl'
        other.touch()
        self.assertEqual(t.prune(self.root, 'fixture'), [old.name])
        self.assertTrue(old.exists())
        t.prune(self.root,'fixture', dry_run=False)
        self.assertTrue(other.exists())
        self.assertFalse(old.exists())
        with self.assertRaises(ValueError):
            t.folder(self.root, '..')
