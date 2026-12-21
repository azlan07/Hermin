from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent_updates import AgentUpdates


class AgentUpdatesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / 'stack'
        self.app = self.root / '9router/app'
        (self.app / '.git').mkdir(parents=True)
        (self.app / '.next').mkdir()
        (self.app / '.next/build').write_text('old')
        db = self.root / '9router/data/db'
        db.mkdir(parents=True)
        (db / 'data.sqlite').write_text('providers')
        self.agents = AgentUpdates(self.root, base / 'home', base / 'bin/opencode')
        self.calls = []
        self.answers = {}
        patcher = patch.object(self.agents, 'sh', side_effect=self.sh)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(self.agents, 'binary', return_value='/bin/tool')
        patcher.start()
        self.addCleanup(patcher.stop)

    def sh(self, args, **kwargs):
        line = ' '.join(str(a) for a in args)
        self.calls.append(line)
        for needle, answer in self.answers.items():
            if needle in line:
                return answer() if callable(answer) else answer
        return 0, ''

    def position(self, needle):
        return next(i for i, line in enumerate(self.calls) if needle in line)

    def test_hermes_check_reads_verdict(self):
        for output, expected in (('✓ Already up to date.', False), ('✓ Up to date with the latest release (stable v1.0.8).', False), ('⚕ Update available: 3 commits behind', True), ('???', None)):
            self.answers = {'--check': (0, output)}
            self.assertIs(self.agents.check('hermes')['available'], expected)
        self.answers = {'--check': (1, 'network down')}
        self.assertFalse(self.agents.check('hermes')['ok'])

    def test_failed_update_still_restarts_what_was_running(self):
        self.answers = {'update --yes': (1, 'boom')}
        self.agents.update('hermes')
        self.assertFalse(self.agents.job()['ok'])
        self.assertIn('boom', self.agents.job()['log'])
        self.assertLess(self.position('stop hermes-gateway'), self.position('update --yes'))
        self.assertLess(self.position('update --yes'), self.position('start hermes-gateway'))

    def test_stopped_services_stay_stopped(self):
        self.answers = {'is-active': (3, '')}
        self.agents.update('hermes')
        self.assertTrue(self.agents.job()['ok'])
        self.assertFalse(any(' stop ' in c or ' start ' in c for c in self.calls))

    def test_router_with_local_changes_is_left_alone(self):
        self.answers = {'status --porcelain': (0, ' M package.json')}
        self.agents.update('router')
        self.assertFalse(self.agents.job()['ok'])
        self.assertFalse(any(' stop ' in c or ' pull ' in c for c in self.calls))

    def test_router_build_failure_keeps_previous_build(self):
        def broken_build():
            (self.app / '.next/build').write_text('half written')
            return 1, 'build error'
        self.answers = {'run build': broken_build}
        self.agents.update('router')
        self.assertFalse(self.agents.job()['ok'])
        self.assertEqual((self.app / '.next/build').read_text(), 'old')
        self.assertTrue(any('start 9router' in c for c in self.calls))
        saved = list((self.root / 'hermin/backups').glob('router-update-*/data.sqlite'))
        self.assertEqual(saved[0].read_text(), 'providers')

    def test_system_node_does_not_reorder_path(self):
        for folder, moved in (('/usr/bin', False), ('/bin', False), ('/opt/node/bin', True)):
            with patch.object(self.agents, 'unit_command', return_value=[folder + '/node']), \
                    patch.dict('os.environ', {'PATH': '/first:/usr/bin'}):
                first = self.agents.environment()['PATH'].split(':')[0]
                self.assertEqual(first == folder, moved, folder)

    def test_one_job_at_a_time_and_known_tools_only(self):
        with self.assertRaises(ValueError):
            self.agents.start('nginx')
        self.agents.state['running'] = True
        with self.assertRaises(ValueError):
            self.agents.start('hermes')


if __name__ == '__main__':
    unittest.main()
