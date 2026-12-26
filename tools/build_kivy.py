#!/usr/bin/env python3
# The Kivy that kivy-vulkan runs on
# =================================
#
# kivy-vulkan is no part of Kivy. It hands Kivy its window, text and
# clipboard with ``kivy.core.register_external_provider``, which a release
# of Kivy 2.3 does not have. So the Kivy it runs on is that release with the
# patches of ``patches/kivy-<version>`` applied, and built without SDL: the
# window of kivy-vulkan is the only one.
#
# This script takes the release's source from PyPI (checked against the
# sha256 PyPI gives for it), applies the patches with PyPatcher
# (https://github.com/Py-Swift/PyPatcher) and builds the wheel into
# ``wheelhouse``::
#
#     python tools/build_kivy.py
#     python tools/build_kivy.py --version 2.3.2 --wheelhouse wheelhouse
#     python tools/build_kivy.py --list
#
# One script for every platform; what differs between them is in the
# ``PLATFORMS`` table below and nowhere else.
#
# The source and the patched copy of it are under ``build/kivy``. The patched
# copy is made again at every run: a patch cannot be applied twice.
#
# An option of Kivy's ``setup.py`` that is set in the environment
# (``USE_SDL2=1``, ...) is kept as it is set.
#
# Needs PyPatcher in the Python that runs this script, and either pip in it
# or ``uv`` on the path.

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

ROOT: Path = Path(__file__).resolve().parent.parent

#: The release of Kivy that is patched when ``--version`` names no other.
KIVY_VERSION: str = '2.3.2'

#: Where PyPI says what a release of Kivy is made of.
PYPI_RELEASE: str = 'https://pypi.org/pypi/kivy/{}/json'

#: How PyPatcher is installed, for the message when it is not there.
PYPATCHER: str = 'git+https://github.com/Py-Swift/PyPatcher@init_upload'

#: The options of Kivy's setup.py every platform is built with: no SDL, and
#: nothing that would be built on one machine and not on the next.
OPTIONS: dict[str, str] = {
    'USE_SDL2': '0',
    'USE_GSTREAMER': '0',
    'USE_PANGOFT2': '0',
}


@dataclass(frozen=True)
class Platform:
    #: The name it is listed by.
    name: str
    #: The options of Kivy's setup.py that are this platform's own.
    options: dict[str, str] = field(default_factory=dict)
    #: Whether a wheel was built and run with this row.
    tried: bool = False


#: By ``sys.platform``.
PLATFORMS: dict[str, Platform] = {
    'darwin': Platform('macOS', tried=True),
    'linux': Platform('Linux', {'USE_X11': '0', 'USE_WAYLAND': '0'}),
    'win32': Platform('Windows'),
}


def log(message: str) -> None:
    print('[kivy] {}'.format(message), flush=True)


def run(command: Sequence[str], env: dict[str, str] | None = None) -> None:
    log(' '.join(command))
    subprocess.run(command, check=True, env=env)


def fetch(version: str, downloads: Path) -> Path:
    # The source archive of the release, kept in `downloads`.
    with urllib.request.urlopen(PYPI_RELEASE.format(version)) as response:
        release = json.load(response)
    sources = [
        entry for entry in release['urls']
        if entry['packagetype'] == 'sdist']
    if len(sources) != 1:
        raise SystemExit(
            'PyPI has {} source archives for Kivy {}'.format(
                len(sources), version))
    source = sources[0]
    archive = downloads / source['filename']
    wanted: str = source['digests']['sha256']
    if not archive.exists():
        downloads.mkdir(parents=True, exist_ok=True)
        log('fetching {}'.format(source['url']))
        partial = archive.with_suffix('.part')
        with urllib.request.urlopen(source['url']) as response, \
                open(partial, 'wb') as fd:
            shutil.copyfileobj(response, fd)
        partial.rename(archive)
    found = hashlib.sha256(archive.read_bytes()).hexdigest()
    if found != wanted:
        raise SystemExit(
            '{} has sha256 {}, PyPI gives {}'.format(archive, found, wanted))
    return archive


def unpack(archive: Path, work: Path) -> Path:
    # A fresh copy of the source: what a build before this one left is gone.
    tree = work / 'source'
    if tree.exists():
        shutil.rmtree(tree)
    tree.mkdir(parents=True)
    with tarfile.open(archive) as tar:
        tar.extractall(tree, filter='data')
    roots = [path for path in tree.iterdir() if path.is_dir()]
    if len(roots) != 1:
        raise SystemExit('{} holds no single folder'.format(archive))
    return roots[0]


def patch(patches: Path, source: Path) -> None:
    if importlib.util.find_spec('py_patcher') is None:
        raise SystemExit(
            'PyPatcher is not installed in {}. Install it with:\n'
            '    pip install {}'.format(sys.executable, PYPATCHER))
    run([
        sys.executable, '-m', 'py_patcher', str(patches), str(source),
        '--in-place'])


def build(source: Path, wheelhouse: Path, platform: Platform) -> None:
    env = dict(os.environ)
    for name, value in {**OPTIONS, **platform.options}.items():
        env.setdefault(name, value)
    wheelhouse.mkdir(parents=True, exist_ok=True)
    if importlib.util.find_spec('pip') is not None:
        command = [
            sys.executable, '-m', 'pip', 'wheel', str(source), '--no-deps',
            '--wheel-dir', str(wheelhouse)]
    elif shutil.which('uv'):
        command = [
            'uv', 'build', '--wheel', '--python', sys.executable,
            '--out-dir', str(wheelhouse), str(source)]
    else:
        raise SystemExit(
            'neither pip (in {}) nor uv is there to build the wheel'.format(
                sys.executable))
    run(command, env)


def print_platforms() -> None:
    for key, platform in PLATFORMS.items():
        options = {**OPTIONS, **platform.options}
        print('{:8} {:8} {}{}'.format(
            key, platform.name,
            ' '.join('{}={}'.format(*item) for item in options.items()),
            '' if platform.tried else '   (not built yet)'))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Builds the patched Kivy that kivy-vulkan runs on.')
    parser.add_argument(
        '--version', default=KIVY_VERSION,
        help='the release of Kivy (default: {})'.format(KIVY_VERSION))
    parser.add_argument(
        '--patches', type=Path, default=None,
        help='the folder of patches (default: patches/kivy-<version>)')
    parser.add_argument(
        '--wheelhouse', type=Path, default=ROOT / 'wheelhouse',
        help='where the wheel is put (default: wheelhouse)')
    parser.add_argument(
        '--work', type=Path, default=ROOT / 'build' / 'kivy',
        help='where the source is kept and patched (default: build/kivy)')
    parser.add_argument(
        '--list', action='store_true',
        help='list the platforms and what each is built with')
    args = parser.parse_args(argv)

    if args.list:
        print_platforms()
        return 0

    platform = PLATFORMS.get(sys.platform)
    if platform is None:
        raise SystemExit(
            'no row for {} in PLATFORMS'.format(sys.platform))
    patches: Path = args.patches or (
        ROOT / 'patches' / 'kivy-{}'.format(args.version))
    if not patches.is_dir():
        raise SystemExit('no patches for Kivy {} ({})'.format(
            args.version, patches))

    archive = fetch(args.version, args.work.resolve() / 'download')
    source = unpack(archive, args.work.resolve())
    patch(patches.resolve(), source)
    build(source, args.wheelhouse.resolve(), platform)
    log('done. The wheel is in {}'.format(args.wheelhouse.resolve()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
