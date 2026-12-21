"""Regressions from the 2026-12-21 audit (AUD-xxx)."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / 'hermin')]

_temp = tempfile.TemporaryDirectory()
BASE = Path(_temp.name)
_env = {'HOME': str(BASE / 'home'), 'HERMIN_ROOT': str(BASE / 'stack'), 'HERMIN_ADMIN_USER': 'tester'}
with patch.dict(os.environ, _env):
    for name in ('settings', 'app'):
        sys.modules.pop(name, None)
    import app
import backup as backup_module
from privacy_policy import native_config, with_policy
from skill_manager import SkillManager

OK_RUN = {'ok': True, 'code': 0, 'stdout': '', 'stderr': ''}
NO_ROUTER = {'ok': False, 'models': [], 'count': 0, 'url': '', 'error': 'offline'}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class AppTest(unittest.TestCase):
    def setUp(self):
        for folder in (BASE / 'home', app.DATA):
            shutil.rmtree(folder, ignore_errors=True)
        app.DATA.mkdir(parents=True)
        for target, value in (('run', OK_RUN), ('get_models', NO_ROUTER), ('opencode_web_state', {})):
            patcher = patch.object(app, target, return_value=value)
            setattr(self, target, patcher.start())
            self.addCleanup(patcher.stop)
        self.handler = app.Handler.__new__(app.Handler)

    def test_001_odd_config_shapes_do_not_crash_state(self):
        for text in ('model: ""', 'model:', 'model: vendor/x', 'terminal: x\napprovals:\nsecurity: 1', '- a'):
            with self.subTest(text=text):
                write(app.CONFIG, text)
                app.state()
        write(app.CONFIG, 'model: vendor/x')
        self.assertEqual(app.state()['model']['default'], 'vendor/x')
        for text in ('model: ""', 'model: vendor/x'):
            write(app.CONFIG, text)
            result = self.handler.save_model({'provider': 'nous', 'default': 'a/b'})
            self.assertTrue(result['ok'], result)
        write(app.CONFIG, 'skills:\nterminal: x')
        SkillManager(app.ROOT, BASE / 'home').files()

    def test_001_non_utf8_file_is_named_in_error(self):
        app.TEXT_FILES['soul'].write_bytes(b'\xff\xfe')
        with self.assertRaisesRegex(ValueError, 'SOUL.md'):
            app.state()

    def test_002_privacy_keeps_chosen_backend(self):
        self.assertEqual(native_config({'terminal': {'backend': 'docker'}})['terminal']['backend'], 'docker')
        self.assertEqual(native_config({'terminal': None})['terminal']['backend'], 'local')

    def test_009_stale_editor_is_refused(self):
        memory = write(app.TEXT_FILES['memory'], 'v1')
        version = app.state()['versions']['memory']
        memory.write_text('v1\nagent added fact')
        payload = {'name': 'memory', 'text': 'mine', 'version': version}
        result = self.handler.save_text(payload)
        self.assertTrue(result.get('conflict'), result)
        self.assertIn('agent added fact', memory.read_text())
        payload['version'] = app.state()['versions']['memory']
        saved = self.handler.save_text(payload)
        self.assertEqual(saved['version'], app.version_of('mine'))

    def test_010_env_export_and_emptied_keys(self):
        env = write(app.ENV_FILE, 'export FOO=1\nOPENAI_API_KEY=abc\n')
        version = app.version_of(env.read_text())
        for text in ('export FOO=1\nOPENAI_API_KEY=\n', '', 'export FOO=1\n'):
            result = self.handler.save_env({'text': text, 'version': version})
            self.assertTrue(result.get('needs_confirm'), result)
        self.assertIn('abc', env.read_text())
        self.assertTrue(self.handler.save_env({'text': 'export FOO=2\n', 'version': version, 'confirm_empty': True})['ok'])
        self.assertEqual(app.parse_env(env.read_text()), {'FOO': '2'})
        self.assertEqual(app.set_env_value('export FOO=1\n', 'FOO', '3'), 'export FOO=3\n')

    def test_012_state_does_not_leak_config_or_units(self):
        write(app.CONFIG, 'model: {default: a, api_key: dummy-secret-config}')
        write(app.SERVICE_UNITS['router'], '[Service]\nEnvironment=K=dummy-secret-unit\nExecStart=x\n')
        self.assertNotIn('dummy-secret', json.dumps(app.state()))
        self.assertIn('dummy-secret-unit', app.service_files()['files']['router'])

    def test_014_only_real_localhost_receives_key(self):
        self.assertTrue(app.is_local_url('http://127.0.0.1:20128/v1'))
        for url in ('http://127.0.0.1.evil.example/v1', 'http://localhost.evil.example/v1', 'http://127.0.0.1@evil.example/v1'):
            self.assertFalse(app.is_local_url(url), url)

    def test_016_symlink_survives_save(self):
        real = write(BASE / 'home/dotfiles/SOUL.md', 'old')
        link = app.TEXT_FILES['soul']
        link.symlink_to(real)
        app.atomic_write(link, 'new')
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(), 'new')

    def test_017_rejected_new_unit_leaves_no_file(self):
        self.run.return_value = {'ok': False, 'code': 1, 'stdout': '', 'stderr': 'bad'}
        path = app.SERVICE_UNITS['router']
        result = self.handler.save_service({'name': 'router', 'text': '[Service]\nExecStart=x', 'version': app.version_of('')})
        self.assertFalse(result['ok'])
        self.assertFalse(path.exists())

    def test_018_privacy_block_respects_memory_limit(self):
        memory = write(app.TEXT_FILES['memory'], 'x' * 2100)
        result = app.restore_privacy()
        self.assertEqual(memory.read_text(), 'x' * 2100)
        self.assertIn('MEMORY.md', result['message'])
        self.assertIn('TUNGGU', app.TEXT_FILES['soul'].read_text())

    def test_019_opencode_without_provider(self):
        write(app.OPENCODE_CONFIG, '{"model": "anthropic/x"}')
        self.assertTrue(app.opencode_model_state()['ok'])
        write(app.OPENCODE_CONFIG, '{// c\n}')
        self.assertIn('JSONC', app.opencode_model_state()['error'])


class SkillTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.manager = SkillManager(self.base / 'stack', self.base / 'home')

    def test_011_delete_shared_skill_takes_links_along(self):
        real = self.base / 'home/.agents/skills/shared'
        write(real / 'SKILL.md', '---\nname: shared\ndescription: d\n---\n')
        link = self.base / 'home/.claude/skills/shared'
        link.parent.mkdir(parents=True)
        link.symlink_to(real, target_is_directory=True)
        item = self.manager.files()[0][0]
        self.assertEqual(item['links'], [str(link)])
        self.manager.control(item['id'], 'delete')
        self.assertFalse(link.is_symlink())
        self.assertFalse(real.exists())

    def test_023_disabled_headroom_is_paused(self):
        answers = {'settings': {'headroomEnabled': False}, 'headroom/status': {'running': False}}
        with patch.object(self.manager, 'router', side_effect=lambda path, *a: answers[path]):
            item = next(x for x in self.manager.inventory()['items'] if x['id'] == 'router:headroom')
        self.assertEqual(item['status'], 'paused')


class BackupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root, self.home = self.base / 'al' / 'stack', self.base / 'al'
        write(self.root / 'hermes/data/SOUL.md', 'soul')

    def test_003_symlinked_skills_restore(self):
        shared = write(self.home / '.agents/skills/x/SKILL.md', 'shared')
        outside = write(self.base / 'elsewhere/y/SKILL.md', 'outside')
        claude = self.home / '.claude/skills'
        claude.mkdir(parents=True)
        (claude / 'x').symlink_to(shared.parent, target_is_directory=True)
        (claude / 'y').symlink_to(outside.parent, target_is_directory=True)
        archive = backup_module.backup(self.root, self.home)
        shared.write_text('broken')
        outside.write_text('untouched')
        backup_module.restore(self.root, self.home, archive, overwrite=True)
        self.assertEqual(shared.read_text(), 'shared')
        self.assertEqual(outside.read_text(), 'untouched')
        self.assertTrue((claude / 'x').is_symlink())

    def test_004_skill_subfolders_are_archived(self):
        skill = self.root / 'hermes/data/skills/x'
        names = ['bin/a', 'tools/a', 'runtime/a', 'cache/a', 'logs']
        for name in names + ['node_modules/a']:
            write(skill / name, name)
        write(self.root / 'hermes/data/tools/skip', 'runtime')
        target = self.base / 'target'
        backup_module.restore(target, self.base / 'h2', backup_module.backup(self.root, self.home))
        for name in names:
            self.assertTrue((target / 'hermes/data/skills/x' / name).is_file(), name)
        self.assertFalse((target / 'hermes/data/skills/x/node_modules').exists())
        self.assertFalse((target / 'hermes/data/tools').exists())

    def test_005_restore_across_filesystems(self):
        write(self.home / '.opencode/a.json', '{}')
        archive = backup_module.backup(self.root, self.home)
        real = os.replace

        def cross_device(source, dest):
            if Path(source).parent != Path(dest).parent:
                raise OSError(18, 'Invalid cross-device link')
            return real(source, dest)

        with patch('backup.os.replace', side_effect=cross_device):
            backup_module.restore(self.base / 't', self.base / 'h2', archive)
        self.assertTrue((self.base / 'h2/.opencode/a.json').is_file())

    def test_015_path_rewrite_stops_at_boundaries(self):
        old_home = str(self.home)
        soul = self.root / 'hermes/data/SOUL.md'
        soul.write_text(f'{self.root}/x {old_home}. "{old_home}" {old_home}bert')
        archive = backup_module.backup(self.root, self.home)
        root, home = self.base / 'alice/stack', self.base / 'alice'
        backup_module.restore(root, home, archive)
        self.assertEqual((root / 'hermes/data/SOUL.md').read_text(),
                         f'{root}/x {home}. "{home}" {old_home}bert')


if __name__ == '__main__':
    unittest.main()
