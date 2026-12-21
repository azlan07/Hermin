"""Check and apply upstream updates for Hermes, 9Router and OpenCode."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import threading
import time
import urllib.request

TOOLS = {'hermes': ('Hermes', ['hermes-gateway.service', 'hermes-dashboard.service']),
         'router': ('9Router', ['9router.service']),
         'opencode': ('OpenCode', ['opencode-web.service'])}
STEP_TIMEOUT = 1800


class AgentUpdates:
    def __init__(self, root, home, opencode_bin):
        self.root, self.home, self.opencode = Path(root), Path(home), Path(opencode_bin)
        self.lock = threading.Lock()
        self.state = {'tool': '', 'running': False, 'ok': None, 'message': '', 'log': ''}

    def job(self):
        return dict(self.state)

    def unit_command(self, unit):
        """ExecStart of a user unit, split into arguments."""
        try:
            text = (self.home / '.config/systemd/user' / unit).read_text(encoding='utf-8')
            line = re.search(r'(?m)^ExecStart=[-@:+!]*(.+)$', text)
            return shlex.split(line.group(1)) if line else []
        except (OSError, ValueError):
            return []

    def binary(self, tool):
        if tool == 'opencode':
            path = str(self.opencode) if self.opencode.is_file() else shutil.which('opencode')
        elif tool == 'hermes':
            used = self.unit_command('hermes-gateway.service')[:1]
            fallback = self.home / '.local/bin/hermes'
            path = (used[0] if used and Path(used[0]).name == 'hermes' else
                    shutil.which('hermes') or (str(fallback) if fallback.is_file() else None))
        else:
            path = self.router_app() and shutil.which('npm', path=self.environment()['PATH'])
        return path

    def router_app(self):
        folders = [self.root / '9router/app']
        for argument in self.unit_command('9router.service'):
            if argument.endswith('custom-server.js'):
                folders += Path(argument).parents
        return next((folder for folder in folders if (folder / '.git').exists()), None)

    def environment(self):
        # The HERMIN unit does not load nvm/fnm, so borrow the Node that runs 9Router.
        node = self.unit_command('9router.service')[:1]
        paths = [str(Path(node[0]).parent)] if node and Path(node[0]).is_absolute() else []
        # A system Node is already on PATH; moving /usr/bin forward would shadow user tools.
        paths = [p for p in paths if p not in ('/bin', '/usr/bin', '/usr/local/bin')]
        paths += [os.environ.get('PATH', '/usr/bin:/bin'), str(self.home / '.local/bin')]
        env = {**os.environ, 'PATH': os.pathsep.join(paths)}
        if (self.root / 'hermes/data').is_dir():
            env['HERMES_HOME'] = str(self.root / 'hermes/data')
        return env

    def sh(self, args, cwd=None, timeout=STEP_TIMEOUT):
        try:
            result = subprocess.run([str(a) for a in args], cwd=cwd or self.home, env=self.environment(),
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                    errors='replace', timeout=timeout)
            return result.returncode, result.stdout + result.stderr
        except subprocess.TimeoutExpired:
            return 124, 'Perintah melewati batas waktu.'
        except OSError as exc:
            return 127, str(exc)

    def require(self, tool):
        if tool not in TOOLS:
            raise ValueError('Aplikasi tidak dikenal.')
        path = self.binary(tool)
        if not path:
            raise ValueError(f'{TOOLS[tool][0]} tidak ditemukan di komputer ini.'
                             + (' Perlu clone git 9Router dan npm.' if tool == 'router' else ''))
        return path

    def check(self, tool):
        path = self.require(tool)
        try:
            available, detail = self.compare(tool, path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {'ok': False, 'available': None, 'error': f'Pembaruan belum bisa diperiksa: {str(exc)[-300:]}'}
        text = {True: 'Pembaruan tersedia', False: 'Sudah versi terbaru', None: 'Status belum pasti'}[available]
        return {'ok': True, 'available': available, 'message': f'{text}. {detail}'.strip()}

    def output(self, args, **kwargs):
        code, text = self.sh(args, timeout=180, **kwargs)
        if code:
            raise ValueError(text.strip() or f'kode {code}')
        return text.strip()

    def compare(self, tool, path):
        if tool == 'hermes':
            text = self.output([path, 'update', '--check'])
            available = True if 'Update available' in text else False if 'up to date' in text.lower() else None
            return available, text.splitlines()[-1][-300:] if available is None and text else ''
        if tool == 'opencode':
            current = re.search(r'\d+\.\d+\.\d+', self.output([path, '--version']))
            with urllib.request.urlopen('https://registry.npmjs.org/@opencode%2Fcli/latest', timeout=15) as response:
                latest = json.load(response)['version']
            if not current:
                return None, f'Terbaru: {latest}.'
            return current.group() != latest, f'Terpasang {current.group()}, terbaru {latest}.'
        app = self.router_app()
        self.output(['git', 'fetch', '--quiet'], cwd=app)
        behind = int(self.output(['git', 'rev-list', '--count', 'HEAD..@{u}'], cwd=app) or 0)
        return behind > 0, f'{behind} commit di belakang.' if behind else ''

    def start(self, tool):
        self.require(tool)
        with self.lock:
            if self.state['running']:
                raise ValueError('Update lain masih berjalan.')
            self.state.update(tool=tool, running=True, ok=None, message='Update berjalan…', log='')
        threading.Thread(target=self.update, args=(tool,), daemon=True).start()
        return {'ok': True, 'message': f'Update {TOOLS[tool][0]} dimulai.'}

    def step(self, args, cwd=None):
        self.log('$ ' + ' '.join(Path(str(a)).name if i == 0 else str(a) for i, a in enumerate(args)))
        code, text = self.sh(args, cwd=cwd)
        self.log(text.strip())
        if code:
            raise ValueError(f'Langkah gagal (kode {code}). Lihat log.')

    def log(self, text):
        self.state['log'] = (self.state['log'] + text + '\n')[-12000:]

    def update(self, tool):
        self.state.update(tool=tool, running=True, ok=None, message='Update berjalan…', log='')
        name, units = TOOLS[tool]
        try:
            path = self.require(tool)
            app = self.router_app() if tool == 'router' else None
            if app and self.output(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=app):
                raise ValueError('Source 9Router punya perubahan lokal; tidak disentuh.')
            active = [u for u in units if self.sh(['systemctl', '--user', 'is-active', '--quiet', u])[0] == 0]
            try:
                for unit in reversed(active):
                    self.step(['systemctl', '--user', 'stop', unit])
                self.apply(tool, path, app)
            finally:
                failed = [u for u in active if self.sh(['systemctl', '--user', 'start', u])[0]]
                if failed:
                    raise ValueError('Layanan gagal dinyalakan lagi: ' + ', '.join(failed))
            self.state.update(ok=True, message=f'{name} selesai diperbarui.')
        except Exception as exc:
            self.state.update(ok=False, message=f'Update {name} gagal: {exc}')
        finally:
            self.state['running'] = False

    def apply(self, tool, path, app):
        if tool == 'hermes':
            self.step([path, 'update', '--yes'])
        elif tool == 'opencode':
            prefix = self.root / 'opencode'
            if Path(path).is_relative_to(prefix) and (prefix / 'lib/node_modules').is_dir():
                npm = shutil.which('npm', path=self.environment()['PATH']) or 'npm'
                self.step([npm, 'install', '--global', '--prefix', prefix, '@opencode/cli@latest'])
            else:
                self.step([path, 'upgrade'])
        else:
            self.update_router(path, app)

    def update_router(self, npm, app):
        saved = self.root / 'hermin/backups' / time.strftime('router-update-%Y%m%d-%H%M%S')
        saved.mkdir(parents=True, mode=0o700, exist_ok=True)
        for file in (self.root / '9router/data/db').glob('data.sqlite*'):
            shutil.copy2(file, saved / file.name)
        build, previous = app / '.next', app / '.next.hermin-previous'
        shutil.rmtree(previous, ignore_errors=True)
        if build.is_dir():
            shutil.copytree(build, previous, symlinks=True)
        try:
            self.step(['git', 'pull', '--ff-only'], cwd=app)
            self.step([npm, 'ci'], cwd=app)
            self.step([npm, 'run', 'build'], cwd=app)
        except BaseException:
            if previous.is_dir():
                shutil.rmtree(build, ignore_errors=True)
                previous.rename(build)
                self.log('Build sebelumnya dipulihkan.')
            raise
        shutil.rmtree(previous, ignore_errors=True)
