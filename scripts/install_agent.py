#!/usr/bin/env python3
"""Export/install shared writing rules without editing host configuration."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import stat
import tempfile
import uuid
import zipfile

NAME = 'civil-thesis-body-writing'
SOURCE = Path(__file__).resolve().parents[1]
ROOT_FILES = {'SKILL.md', 'README.md', 'README.en.md', 'LICENSE', 'LICENSE.txt', 'NOTICE', 'NOTICE.txt'}
DIRECTORIES = {'references', 'assets'}
PCSP = {f'scripts/pcsp_research/{name}.py' for name in (
    'capability', 'check', 'check_writing', 'claims', 'evidence', 'first_pair', 'handoff',
    'inclined', 'ledger', 'opening', 'pcsp_paths', 'proof', 'protocol', 'reproduce',
    'research', 'response', 'review', 'transfer',
)}
FIGURE_DATA = {f'references/figures/{name}.json' for name in ('terms', 'sources', 'links', 'lessons')}
TOOLS = PCSP | {'scripts/research_io.py', 'scripts/research_model.py', 'scripts/research_history.py', 'scripts/research_outputs.py', 'scripts/research_inquiry.py', 'scripts/research_design.py',
                'scripts/research_agent.py', 'scripts/research_methods.py', 'scripts/pcsp.py', 'scripts/research_claims.py', 'scripts/audit_numeric_consistency.py', 'scripts/civil_visuals.py', 'scripts/figure_quality.py', 'scripts/figure_layout.py', 'scripts/figure_annotations.py', 'scripts/figure_composition.py', 'scripts/figure_print.py', 'scripts/figure_panels.py', 'scripts/figure_elements.py',
                'scripts/figure_terms.py', 'scripts/figure_checks.py'}
SUFFIXES = {'.md', '.yaml', '.yml', '.py', '.svg', '.png', '.jpg', '.jpeg', '.json', '.txt'}


def linked(path: Path) -> bool:
    try:
        attrs = getattr(path.lstat(), 'st_file_attributes', 0)
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(attrs & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0))


def payload(source: Path, agent: str) -> dict[str, bytes]:
    result = {}
    # Traverse exportable directories only. Avoid virtual environments, worktrees and VCS metadata.
    paths = [source / name for name in ROOT_FILES | TOOLS]
    for name in DIRECTORIES:
        directory = source / name
        if linked(directory):
            raise ValueError(f'Linked resource is not exportable: {name}')
        paths.extend(directory.rglob('*'))
    for path in sorted(paths):
        rel = path.relative_to(source)
        if any(p.startswith('.') or p == '__pycache__' for p in rel.parts):
            continue
        if linked(path) or source.resolve() not in path.resolve().parents:
            raise ValueError(f'Linked resource is not exportable: {rel}')
        if not path.is_file() or rel.as_posix() == 'references/mechanics/自测.py':
            continue
        table = rel.parts[:2] == ('references', 'mechanics') and path.suffix.lower() == '.tsv'
        if str(rel) not in ROOT_FILES and path.suffix.lower() not in SUFFIXES and not table:
            continue
        result[rel.as_posix()] = path.read_bytes()
    for required in ('SKILL.md', 'references/index.md', 'references/workflows/agent-compatibility.md', *sorted(TOOLS | FIGURE_DATA)):
        if required not in result:
            raise ValueError(f'Missing required resource: {required}')
    if agent == 'workbuddy':
        text = result['SKILL.md'].decode('utf-8-sig').replace('\r\n', '\n')
        if not text.startswith('---\n'):
            raise ValueError('Invalid SKILL.md frontmatter')
        _, metadata, body = text.split('---', 2)
        if 'display_name:' in metadata:
            raise ValueError('Unexpected existing platform metadata')
        metadata += ('display_name: 土木论文写作\ndisplay_name_en: Civil Engineering Thesis Writing\n'
                     'description_zh: 土木工程研究写作、力学术语英汉对照、专业校对与论证审查、文献核查、科研绘图、模型展示与审稿修订。\n'
                     'description_en: Civil-engineering research writing, mechanics terminology, technical reviews, sources, scientific figures, models and reviewer revision.\n'
                     'version: "0.1.0"\nauthor: "JackYStack repository maintainers"\n')
        result['SKILL.md'] = ('---' + metadata + '---' + body).encode('utf-8')
    return result


def destination(agent: str, scope: str, project: Path | None, home: Path | None = None) -> Path:
    if scope == 'project':
        if project is None or not project.is_dir():
            raise ValueError('Project scope requires an existing --project-root directory')
        root = project.resolve()
    else:
        if project is not None:
            raise ValueError('--project-root is valid only with --scope project')
        if agent == 'workbuddy':
            raise ValueError('Use WorkBuddy local-package upload for personal skills; no global directory is assumed')
        root = home or Path.home()
    return root / ('.claude' if agent == 'claude-code' else '.codebuddy') / 'skills' / NAME


def check_location(source: Path, target: Path):
    source, resolved = source.resolve(), target.resolve()
    if source == resolved or source in resolved.parents or resolved in source.parents:
        raise ValueError('Source and destination must not contain each other')
    for path in (target, *target.parents):
        if linked(path):
            raise ValueError('Linked destination or parent is not supported')


def install(source: Path, target: Path, agent: str, replace: bool = False) -> Path | None:
    check_location(source, target)
    files = payload(source, agent)
    if target.exists() and (not target.is_dir() or not replace):
        raise ValueError('Destination exists; inspect it and use --replace to back it up before updating')
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    with tempfile.TemporaryDirectory(prefix='.skill-stage-', dir=target.parent) as staging:
        staged = Path(staging) / NAME
        for name, content in files.items():
            path = staged / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        if target.exists():
            stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
            backup = target.with_name(f'{NAME}.bak-{stamp}-{uuid.uuid4().hex[:8]}')
            target.rename(backup)
        try:
            staged.rename(target)
        except OSError:
            if backup is not None and not target.exists():
                backup.rename(target)
            raise
    return backup


def package(source: Path, output: Path, agent: str):
    if output.suffix.lower() != '.zip':
        raise ValueError('Package output must end in .zip')
    check_location(source, output)
    files = payload(source, agent)
    output.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with output.open('xb') as stream:
            created = True
            with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for name, content in files.items():
                    archive.writestr(f'{NAME}/{name}', content)
    except Exception:
        if created:
            output.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    setup = commands.add_parser('install')
    setup.add_argument('--agent', choices=('claude-code', 'workbuddy'), required=True)
    setup.add_argument('--scope', choices=('user', 'project'), required=True)
    setup.add_argument('--project-root', type=Path)
    setup.add_argument('--replace', action='store_true')
    export = commands.add_parser('package')
    export.add_argument('--agent', choices=('claude-code', 'workbuddy'), required=True)
    export.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.operation == 'install':
            target = destination(args.agent, args.scope, args.project_root)
            backup = install(SOURCE, target, args.agent, args.replace)
            print(f'Installed for {args.agent}: {target}')
            if backup:
                print(f'Previous installation retained: {backup}')
            print('Open the intended project/session and confirm skill discovery; no host settings were changed.')
        else:
            package(SOURCE, args.output, args.agent)
            print(f'Package created for {args.agent}: {args.output.resolve()}')
            print('Import and enable it in the host; package creation does not prove host acceptance.')
    except (ValueError, OSError) as error:
        parser.exit(1, f'Not installed/exported: {error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
