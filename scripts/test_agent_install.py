"""Isolated deployment tests; these do not invoke an agent or mutate user profiles."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import install_agent as installer


class AgentInstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        for path, content in {
            'SKILL.md': '---\nname: civil-thesis-body-writing\ndescription: Write civil engineering prose.\n---\nRead references/workflows/agent-compatibility.md.\n',
            'references/index.md': 'Topic guides.\n',
            **{name: 'print(1)\n' for name in installer.PCSP},
            'scripts/research_io.py': 'print(1)\n',
            'scripts/research_outputs.py': 'print(1)\n',
            'scripts/research_history.py': 'print(1)\n',
            'scripts/research_model.py': 'print(1)\n',
            'scripts/research_inquiry.py': 'print(1)\n',
            'scripts/research_design.py': 'print(1)\n',
            'scripts/research_agent.py': 'print(1)\n',
            'scripts/research_methods.py': 'print(1)\n',
            'scripts/pcsp.py': 'print(1)\n',
            'scripts/civil_visuals.py': 'print(1)\n',
            'scripts/research_claims.py': 'print(1)\n',
            'scripts/figure_quality.py': 'print(1)\n',
            'scripts/figure_layout.py': 'print(1)\n',
            'scripts/figure_annotations.py': 'print(1)\n',
            'scripts/figure_composition.py': 'print(1)\n',
            'scripts/figure_print.py': 'print(1)\n',
            'scripts/figure_panels.py': 'print(1)\n',
            'scripts/figure_elements.py': 'print(1)\n',
            'scripts/figure_terms.py': 'print(1)\n',
            'scripts/figure_checks.py': 'print(1)\n',
            **{name: '[]\n' for name in installer.FIGURE_DATA},
            'references/workflows/agent-compatibility.md': 'Keep host boundaries.\n',
            'references/style/example.md': 'Keep uncertainty.\n',
            'references/style/notes.tsv': 'do not export\n',
            'agents/openai.yaml': 'Codex only\n',
            '.git/config': 'do not export\n',
            'scripts/__pycache__/cached.pyc': 'do not export\n',
            'scripts/install.ps1': 'do not export\n',
            'scripts/tool.py': 'print("ok")\n',
            'scripts/audit_numeric_consistency.py': 'print(2)\n',
            'scripts/test_agent_install.py': 'do not export\n',
            'private.md': 'not part of public skill\n',
            'LICENSE': 'Preserve distribution terms.\n',
        }.items():
            target = self.source / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding='utf-8')

    def test_claude_user_location(self):
        self.assertEqual(installer.destination('claude-code', 'user', None, self.root), self.root / '.claude/skills' / installer.NAME)

    def test_project_locations(self):
        for agent, folder in [('claude-code', '.claude'), ('workbuddy', '.codebuddy')]:
            self.assertEqual(installer.destination(agent, 'project', self.root), self.root / folder / 'skills' / installer.NAME)

    def test_project_requires_directory(self):
        for value in (None, self.root / 'missing'):
            with self.assertRaises(ValueError):
                installer.destination('workbuddy', 'project', value)

    def test_personal_workbuddy_is_explicitly_unsupported(self):
        with self.assertRaises(ValueError):
            installer.destination('workbuddy', 'user', None)

    def test_user_scope_rejects_project_argument(self):
        with self.assertRaises(ValueError):
            installer.destination('claude-code', 'user', self.root)

    def test_install_copies_references_and_runtime_tools(self):
        target = self.root / 'project/.claude/skills' / installer.NAME
        installer.install(self.source, target, 'claude-code')
        for name in ('SKILL.md', 'references/index.md', *installer.TOOLS, 'references/style/example.md'):
            self.assertEqual((target / name).read_bytes(), (self.source / name).read_bytes())
        self.assertFalse((target / 'agents').exists())

    def test_existing_install_preserved_without_replace(self):
        target = self.root / 'target'
        target.mkdir()
        (target / 'custom.txt').write_text('preserve me')
        with self.assertRaises(ValueError):
            installer.install(self.source, target, 'claude-code')
        self.assertEqual((target / 'custom.txt').read_text(), 'preserve me')

    def test_replace_retains_backup(self):
        target = self.root / 'target'
        target.mkdir()
        (target / 'custom.txt').write_text('preserve me')
        backup = installer.install(self.source, target, 'claude-code', replace=True)
        self.assertEqual((backup / 'custom.txt').read_text(), 'preserve me')
        self.assertTrue((target / 'SKILL.md').is_file())

    def test_overlap_refused(self):
        for target in (self.source, self.source / 'nested', self.root):
            with self.assertRaises(ValueError):
                installer.install(self.source, target, 'claude-code', replace=True)

    def test_workbuddy_metadata_does_not_change_source(self):
        original = (self.source / 'SKILL.md').read_bytes()
        exported = installer.payload(self.source, 'workbuddy')['SKILL.md'].decode()
        for key in ('display_name:', 'display_name_en:', 'description_zh:', 'description_en:', 'version:', 'author:'):
            self.assertIn(key, exported)
        self.assertEqual((self.source / 'SKILL.md').read_bytes(), original)
        self.assertEqual(exported.split('---', 2)[2], original.decode().replace('\r\n', '\n').split('---', 2)[2])

    def test_export_excludes_nonportable_and_unknown_files(self):
        names = installer.payload(self.source, 'workbuddy')
        self.assertNotIn('.git/config', names)
        self.assertNotIn('private.md', names)
        self.assertNotIn('agents/openai.yaml', names)
        self.assertNotIn('scripts/install.ps1', names)
        self.assertNotIn('references/style/notes.tsv', names)
        self.assertNotIn('scripts/tool.py', names)
        self.assertNotIn('scripts/test_agent_install.py', names)
        self.assertTrue(installer.TOOLS.issubset(names))
        self.assertIn('LICENSE', names)

    def test_zip_structure_and_unicode_paths(self):
        output = self.root / '\u5bfc\u51fa' / 'skill.zip'
        installer.package(self.source, output, 'workbuddy')
        with zipfile.ZipFile(output) as archive:
            self.assertIsNone(archive.testzip())
            self.assertIn(installer.NAME + '/SKILL.md', archive.namelist())
            self.assertTrue(all(n.startswith(installer.NAME + '/') and '..' not in Path(n).parts for n in archive.namelist()))

    def test_existing_zip_not_overwritten(self):
        output = self.root / 'skill.zip'
        output.write_bytes(b'old archive')
        with self.assertRaises(FileExistsError):
            installer.package(self.source, output, 'workbuddy')
        self.assertEqual(output.read_bytes(), b'old archive')

    def test_missing_core_fails_before_install(self):
        (self.source / 'references/index.md').unlink()
        with self.assertRaises(ValueError):
            installer.install(self.source, self.root / 'target', 'claude-code')
        self.assertFalse((self.root / 'target').exists())

    def test_missing_tool_is_reported(self):
        (self.source / 'scripts/civil_visuals.py').unlink()
        with self.assertRaisesRegex(ValueError, 'civil_visuals'):
            installer.payload(self.source, 'workbuddy')

    def test_users_can_find_the_starting_points_in_every_export(self):
        page = 'references/starting-points.md'
        for host in ('codex', 'claude-code', 'workbuddy'):
            with self.subTest(host=host):
                files = installer.payload(installer.SOURCE, host)
                self.assertIn(page, files)
                self.assertIn(f'({page})', files['SKILL.md'].decode('utf-8'))
                self.assertIn(f'({page})', files['README.md'].decode('utf-8'))

    def test_real_packages_keep_guides_and_exclude_maintenance(self):
        root = installer.SOURCE
        guides = {p.relative_to(root).as_posix() for p in (root / 'references').rglob('*.md')}
        for host in ('claude-code', 'workbuddy'):
            with self.subTest(host=host):
                files = installer.payload(root, host)
                self.assertFalse(guides - files.keys())
                self.assertFalse(any(p.startswith('docs/') for p in files))
                self.assertEqual({p for p in files if p.startswith('scripts/')}, installer.TOOLS)

    def test_offline_mechanics_survives_export(self):
        root = installer.SOURCE
        library = Path('references/mechanics')

        def check(folder):
            return json.loads(subprocess.check_output(
                [sys.executable, '-B', '-X', 'utf8', str(folder / library / '调用.py'), '核验'],
                cwd=self.root,
            ))

        expected = check(root)
        expected['来源地址去重'] = 0
        for host in ('claude-code', 'workbuddy'):
            with self.subTest(host=host):
                target = self.root / host
                installer.install(root, target, host)
                self.assertFalse((target / library / '自测.py').exists())
                self.assertFalse((target / library / '.local').exists())
                self.assertEqual(check(target), expected)
                query = subprocess.check_output(
                    [sys.executable, '-B', '-X', 'utf8', str(target / library / '调用.py'),
                     '检索', 'X10', '--含来源', '--json'], cwd=self.root,
                )
                result = json.loads(query)
                self.assertEqual(result['学科'][0]['编号'], 'X10')
                self.assertTrue(result['依据'])
                self.assertIn('来源说明', result)
                self.assertNotIn('地址', result['依据'][0])

    def test_failed_replacement_restores_original(self):
        target = self.root / 'target'
        target.mkdir()
        (target / 'custom.txt').write_text('preserve me')
        original_rename = Path.rename

        def rename(path, destination):
            if path.name == installer.NAME:
                raise OSError('simulated final placement failure')
            return original_rename(path, destination)

        with mock.patch.object(Path, 'rename', rename):
            with self.assertRaises(OSError):
                installer.install(self.source, target, 'claude-code', replace=True)
        self.assertEqual((target / 'custom.txt').read_text(), 'preserve me')

    def test_linked_destination_is_refused(self):
        target = self.root / 'target'
        with mock.patch.object(installer, 'linked', side_effect=lambda p: p == target):
            with self.assertRaises(ValueError):
                installer.install(self.source, target, 'claude-code')

    def test_cli_project_install(self):
        result = subprocess.run([sys.executable, '-X', 'utf8', str(installer.SOURCE / 'scripts/install_agent.py'), 'install', '--agent', 'workbuddy', '--scope', 'project', '--project-root', str(self.root)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr)
        installed = self.root / '.codebuddy/skills' / installer.NAME
        self.assertTrue((installed / 'references/workflows/agent-compatibility.md').is_file())
        text = (installed / 'SKILL.md').read_text(encoding='utf-8')
        self.assertIn('display_name_en:', text)


if __name__ == '__main__':
    unittest.main()
