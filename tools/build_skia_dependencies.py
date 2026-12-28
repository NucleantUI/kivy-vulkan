#!/usr/bin/env python3
# Skia for kivy-vulkan
# ====================
#
# Builds Skia from the upstream source (``SKIA``) and fills
# ``$KIVY_DEPS_ROOT/dist`` with what kivy-vulkan's Skia is built against:
#
# ``dist/<lib>/libskia.a``
#     Skia and the libraries it brings (FreeType, HarfBuzz, expat, libpng,
#     libjpeg-turbo, libwebp, zlib, wuffs), in one static library.
# ``dist/<lib>/libsvg.a``, ``libskparagraph.a``, ``libskshaper.a``,
# ``libskunicode_icu.a``, ``libskunicode_core.a``, ``libskresources.a``
#     Skia's modules (``MODULES``), each a library of its own. kivy-vulkan
#     links none of them.
# ``dist/<lib>/libskia.defines``
#     the defines it was built with, one a line. What includes Skia's
#     headers has to be compiled with the same: its classes are laid out by
#     them. ``setup.py`` reads this file.
# ``dist/include/skia``
#     its headers and the modules', laid out as in Skia's own tree
#     (``include/core/...``, ``modules/svg/include/...``).
# ``dist/Skia.xcframework`` (Apple)
#     the same libraries and headers, in the folders skia-python looks for
#     a Skia that is already built.
#
# One script for every platform; what differs between them is in the
# ``PLATFORMS`` table below and nowhere else.
#
# What is built: Ganesh on Vulkan and no other GPU backend; FreeType, and
# the system's fonts on Apple; the png, jpeg, webp, gif, bmp, ico and wbmp
# decoders; the png, jpeg and webp encoders; text shaping and paragraphs
# (HarfBuzz, ICU), SVG and PDF.
#
# kivy-vulkan itself draws text and images with the first library alone.
# The rest is there for skia-python: it draws on a surface of this Skia
# (``kivy_vulkan.graphics.skia_instructions``), so it has to be built
# against this very build, and it binds all of Skia. It is pointed here
# with the variables this script prints when it is done, and built as it
# is.
#
# Sources and build trees are under ``$KIVY_DEPS_ROOT/build/skia``. Only the
# third-party sources this configuration compiles are fetched
# (``SKIA_DEPS``), at the commits Skia's ``DEPS`` pins: Skia's own
# ``tools/git-sync-deps`` takes all of them, several GiB.
#
# Needs git and ninja, and on Apple's platforms Xcode. ``gn`` is fetched by
# Skia's own ``bin/fetch-gn``.
#
# ::
#
#     uv run tools/build_skia_dependencies.py
#     uv run tools/build_skia_dependencies.py --arch x86_64
#     uv run tools/build_skia_dependencies.py --platform android
#     uv run tools/build_skia_dependencies.py --list
#
# ``KIVY_DEPS_ROOT`` (default ``./kivy-dependencies`` beside ``tools``) is
# read from the environment when ``--deps-root`` is not given.

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_vulkan_dependencies as common  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Sequence

common.LOG_NAME = 'skia-deps'
log = common.log
host_platform = common.host_platform
DependencyError = common.DependencyError

# -----------------------------------------------------------------------------
# What is built

#: Upstream Skia: (repository, commit). The commit is on ``chrome/m144``.
SKIA: tuple[str, str] = (
    'https://skia.googlesource.com/skia.git',
    '2708a1b1540e59b8e3407405b0c991a5c7b69523')

#: The paths of Skia's ``DEPS`` this configuration compiles.
SKIA_DEPS: tuple[str, ...] = (
    'third_party/externals/expat',
    'third_party/externals/freetype',
    'third_party/externals/harfbuzz',
    'third_party/externals/icu',
    'third_party/externals/libjpeg-turbo',
    'third_party/externals/libpng',
    'third_party/externals/libwebp',
    'third_party/externals/vulkan-headers',
    'third_party/externals/vulkanmemoryallocator',
    'third_party/externals/wuffs',
    'third_party/externals/zlib',
)

#: gn arguments of every platform.
GN_ARGS: tuple[str, ...] = (
    'is_official_build=true',
    'is_debug=false',

    # GPU: Ganesh on Vulkan and nothing else. No Vulkan library is linked:
    # Skia is handed the device's functions when a context is made.
    'skia_enable_ganesh=true',
    'skia_enable_graphite=false',
    'skia_use_vulkan=true',
    'skia_use_gl=false',
    'skia_use_metal=false',
    'skia_use_dawn=false',
    'skia_use_angle=false',

    # Fonts: FreeType, and a font manager that loads the files it is given.
    'skia_use_freetype=true',
    'skia_use_system_freetype2=false',
    'skia_enable_fontmgr_custom_empty=true',

    # Codecs. An official build takes the system's libraries unless told
    # otherwise; Skia's own copies keep the library whole.
    'skia_use_zlib=true',
    'skia_use_system_zlib=false',
    'skia_use_libpng_decode=true',
    'skia_use_libpng_encode=true',
    'skia_use_system_libpng=false',
    'skia_use_libjpeg_turbo_decode=true',
    'skia_use_libjpeg_turbo_encode=true',
    'skia_use_system_libjpeg_turbo=false',
    'skia_use_libwebp_decode=true',
    'skia_use_libwebp_encode=true',
    'skia_use_system_libwebp=false',
    'skia_use_wuffs=true',

    # Text shaping and paragraphs, SVG and PDF: what skia-python binds
    # beside the library itself. With HarfBuzz and ICU there, the shaper,
    # the paragraph and the unicode modules are built too.
    'skia_use_harfbuzz=true',
    'skia_use_system_harfbuzz=false',
    'skia_use_icu=true',
    'skia_use_system_icu=false',
    'skia_enable_svg=true',
    'skia_use_expat=true',
    'skia_use_system_expat=false',
    'skia_enable_pdf=true',

    # Not built: animations, raw photos, tracing and Skia's tools.
    'skia_enable_skottie=false',
    'skia_use_piex=false',
    'skia_use_dng_sdk=false',
    'skia_use_lua=false',
    'skia_use_perfetto=false',
    'skia_use_xps=false',
    'skia_enable_tools=false',
)

#: Skia is built without RTTI unless asked; the extension that links it is
#: built with, and a class of ours deriving from one of Skia's would not link.
RTTI = 'extra_cflags_cc=["-frtti"]'

#: A define of the library's own build, not for what uses it.
PRIVATE_DEFINES: tuple[str, ...] = ('SKIA_IMPLEMENTATION=1',)

#: Skia's modules that are built beside the library, each into a library
#: of its own: the name of its target -> where its headers are in Skia's
#: tree ('' for one that has none of its own).
MODULES: dict[str, str] = {
    'svg': 'modules/svg/include',
    'skparagraph': 'modules/skparagraph/include',
    'skshaper': 'modules/skshaper/include',
    'skunicode_icu': 'modules/skunicode/include',
    'skunicode_core': '',
    'skresources': 'modules/skresources/include',
}

#: Where the headers are in Skia's tree. ``include`` reaches into skcms.
HEADER_DIRECTORIES: tuple[str, ...] = ('include', 'modules/skcms') + tuple(
    directory for directory in MODULES.values() if directory)

#: A line of Skia's ``BUILD.gn`` that is taken out before the build. With
#: this define a path cannot be changed once it is made, and is laid out
#: differently. Skia sets it for its own build files only ("our clients
#: don't use our GN files directly"); what is compiled against this build
#: and edits a path, as skia-python does, needs it gone. skia-python's own
#: build of Skia takes it out the same way.
REMOVED_BUILD_LINES: tuple[str, ...] = ('"SK_HIDE_PATH_EDIT_METHODS",',)


@dataclass(frozen=True)
class Platform:
    #: gn's ``target_os``.
    target_os: str
    #: What ``--arch`` accepts -> gn's ``target_cpu``.
    cpus: dict[str, str]
    #: gn arguments on top of ``GN_ARGS``. ``{ndk}`` is replaced.
    gn_args: tuple[str, ...] = ()
    #: The platform can only be built on these hosts.
    hosts: tuple[str, ...] = ('macos', 'linux', 'windows')
    #: An ``--arch`` that means every one of ``cpus`` joined in one library
    #: (``lipo``). Empty: the platform has no such thing.
    joined: str = ''
    #: Library directory in ``dist``, as ``setup.py`` expects it for this
    #: platform. ``{arch}`` is replaced.
    lib_dir: str = 'lib'
    library: str = 'libskia.a'
    #: The library of a module; ``{}`` is the module's name.
    module_library: str = 'lib{}.a'
    #: The folder of ``dist`` skia-python is pointed at, laid out as the
    #: slice of an xcframework it looks into; ``{archs}`` is replaced by
    #: the architectures, as Xcode joins them. Empty: the platform has
    #: none.
    framework_slice: str = ''
    #: The variables skia-python's build reads, to print when the build is
    #: done. ``{dist}`` and ``{source}`` are replaced.
    skia_python: tuple[str, ...] = ()
    notes: str = ''


#: One row per platform. This is the only place platforms differ.
PLATFORMS: dict[str, Platform] = {
    'macos': Platform(
        target_os='mac',
        cpus={'x86_64': 'x64', 'arm64': 'arm64'},
        joined='universal',
        hosts=('macos',),
        gn_args=(RTTI,),
        framework_slice='Skia.xcframework/macos-{archs}',
        skia_python=(
            'SKIA_XCFRAMEWORK={dist}/Skia.xcframework',
            'SKIA_SOURCE={source}'),
        notes='Runs on macOS 11 and later: Skia sets that itself.'),
    'linux': Platform(
        target_os='linux',
        cpus={'x86_64': 'x64', 'aarch64': 'arm64'},
        hosts=('linux',),
        gn_args=(
            RTTI,
            # Fonts come from the files Kivy names, not from the system's
            # configuration.
            'skia_use_fontconfig=false',
            'skia_use_x11=false',
        )),
    'windows': Platform(
        target_os='win',
        cpus={'x86_64': 'x64'},
        hosts=('windows',),
        library='skia.lib',
        module_library='{}.lib',
        gn_args=(
            # The DLL C runtime, as Python's extensions use; RTTI and
            # exceptions as MSVC spells them.
            'extra_cflags=["/MD"]',
            'extra_cflags_cc=["/GR", "/EHsc"]',
        )),
    'android': Platform(
        target_os='android',
        cpus={'arm64-v8a': 'arm64', 'x86_64': 'x64'},
        lib_dir='libs/{arch}',
        gn_args=(
            RTTI,
            'ndk="{ndk}"',
            'ndk_api=26',
        ),
        notes='Building needs ANDROID_NDK_HOME.'),
    # iOS: not written yet. It takes a build per slice (device, simulator)
    # and making an xcframework of them.
}


# -----------------------------------------------------------------------------
# Steps

@dataclass
class Job:
    platform_name: str
    platform: Platform
    #: The name the library is installed under ('' , an arch, or the
    #: platform's ``joined``) and the architectures built for it.
    arch: str
    cpus: tuple[str, ...]
    dist: Path
    build_root: Path
    clean: bool = False
    jobs: int = 0
    copied: list[Path] = field(default_factory=list)

    @property
    def lib_dir(self) -> Path:
        return self.dist / self.platform.lib_dir.format(arch=self.arch)


def remove_build_lines(source: Path) -> None:
    # Takes REMOVED_BUILD_LINES out of Skia's BUILD.gn; nothing when they
    # are out already.
    build_file = source / 'BUILD.gn'
    lines = build_file.read_text().split('\n')
    kept = [line for line in lines
            if line.strip() not in REMOVED_BUILD_LINES]
    if len(kept) != len(lines):
        build_file.write_text('\n'.join(kept))
        log('BUILD.gn: took out {}'.format(', '.join(REMOVED_BUILD_LINES)))


def fetch(source: Path, log_path: Path) -> Path:
    url, ref = SKIA
    common.fetch_source(url, ref, source, log_path)
    remove_build_lines(source)
    pinned = common.read_deps(source / 'DEPS')
    for path in SKIA_DEPS:
        if path not in pinned:
            raise DependencyError(
                '{} is not in the DEPS of Skia {}'.format(path, ref))
        common.fetch_source(
            pinned[path][0], pinned[path][1], source / path, log_path)

    gn = source / 'bin' / ('gn.exe' if sys.platform == 'win32' else 'gn')
    if not gn.exists():
        # Skia's own script: the gn its build files are written for.
        common.run([sys.executable, 'bin/fetch-gn'], source, log_path)
    return gn


def gn_arguments(job: Job, cpu: str) -> list[str]:
    ndk = os.environ.get('ANDROID_NDK_HOME', '')
    if '{ndk}' in ''.join(job.platform.gn_args) and not ndk:
        raise DependencyError('ANDROID_NDK_HOME is not set')
    args = list(GN_ARGS)
    args += [arg.format(ndk=ndk) if '{ndk}' in arg else arg
             for arg in job.platform.gn_args]
    args += ['target_os="{}"'.format(job.platform.target_os),
             'target_cpu="{}"'.format(job.platform.cpus[cpu])]
    return args


def read_defines(gn: Path, source: Path, tree: Path) -> list[str]:
    # The defines the library's own sources are compiled with, without the
    # one that says "this is Skia itself".
    result = subprocess.run(
        [str(gn), 'desc', str(tree), '//:skia', 'defines'],
        cwd=str(source), capture_output=True, text=True)
    if result.returncode != 0:
        raise DependencyError(
            'gn desc failed:\n' + result.stdout + result.stderr)
    return [line.strip() for line in result.stdout.splitlines()
            if line.strip() and line.strip() not in PRIVATE_DEFINES]


def library_names(platform: Platform) -> list[str]:
    # The files a build makes: Skia's library, then the modules'.
    return [platform.library] + [
        platform.module_library.format(module) for module in MODULES]


def build_one(
        job: Job, gn: Path, source: Path, cpu: str,
        log_path: Path) -> tuple[list[str], Path]:
    # Returns (the defines, the build tree) of one architecture. The tree
    # holds the libraries of library_names().
    tree = source / 'out' / '{}-{}'.format(job.platform_name, cpu)
    log('building Skia for {} {} ({})'.format(job.platform_name, cpu, tree))
    common.run(
        [gn, 'gen', tree, '--args=' + ' '.join(gn_arguments(job, cpu))],
        source, log_path)
    # By the files they make: a module's name alone can be more than one
    # target.
    command = ['ninja', '-C', tree, *library_names(job.platform)]
    if job.jobs:
        command += ['-j', str(job.jobs)]
    common.run(command, source, log_path)

    for name in library_names(job.platform):
        if not (tree / name).exists():
            raise DependencyError('the build left no {}'.format(tree / name))
    return read_defines(gn, source, tree), tree


def install_headers(job: Job, source: Path) -> None:
    root = job.dist / 'include' / 'skia'
    if root.exists():
        shutil.rmtree(root)

    def not_headers(directory: str, names: list[str]) -> list[str]:
        return [name for name in names
                if not os.path.isdir(os.path.join(directory, name))
                and not name.endswith('.h')]

    for directory in HEADER_DIRECTORIES:
        shutil.copytree(
            source / directory, root / directory, ignore=not_headers)
    job.copied.append(root)


def install_framework_slice(job: Job) -> None:
    # What skia-python reads of an xcframework: a folder named after the
    # platform and its architectures, with ``Headers`` and the libraries
    # in it. Links to what is in dist already, not a second copy.
    if not job.platform.framework_slice:
        return
    # As Xcode names a slice: the architectures in order, joined by '_'.
    archs = '_'.join(sorted(job.cpus))
    slice_dir = job.dist / job.platform.framework_slice.format(archs=archs)
    if slice_dir.parent.exists():
        shutil.rmtree(slice_dir.parent)
    slice_dir.mkdir(parents=True)

    def link(name: str, target: Path) -> None:
        (slice_dir / name).symlink_to(
            os.path.relpath(target, slice_dir),
            target_is_directory=target.is_dir())

    link('Headers', job.dist / 'include' / 'skia')
    for name in library_names(job.platform):
        link(name, job.lib_dir / name)
    job.copied.append(slice_dir.parent)


def build(job: Job) -> None:
    if host_platform() not in job.platform.hosts:
        raise DependencyError(
            'Skia for {} is built on {}, not on {}'.format(
                job.platform_name, ' or '.join(job.platform.hosts),
                host_platform()))
    root = job.build_root / 'skia'
    source = root / 'src'
    log_path = root / 'build.log'
    common.need_room(root)

    gn = fetch(source, log_path)
    built = [build_one(job, gn, source, cpu, log_path) for cpu in job.cpus]

    job.lib_dir.mkdir(parents=True, exist_ok=True)
    for name in library_names(job.platform):
        target = job.lib_dir / name
        if len(built) == 1:
            common.copy_file(built[0][1] / name, target)
        else:
            common.run(
                ['lipo', '-create', *[tree / name for _, tree in built],
                 '-output', target], root, log_path)
        job.copied.append(target)

    # Joined architectures: what holds for all of them. They differ only in
    # defines about the processor, which no header reads.
    defines = [define for define in built[0][0]
               if all(define in other for other, _ in built)]
    defines_path = (job.lib_dir / job.platform.library).with_suffix(
        '.defines')
    defines_path.write_text('\n'.join(defines) + '\n')
    job.copied.append(defines_path)

    install_headers(job, source)
    install_framework_slice(job)
    if job.clean:
        for _, tree in built:
            shutil.rmtree(tree)


# -----------------------------------------------------------------------------
# Command line

def print_platforms() -> None:
    url, ref = SKIA
    print('Skia {} ({})'.format(ref, url))
    for name, platform in PLATFORMS.items():
        archs = list(platform.cpus)
        if platform.joined:
            archs.insert(0, platform.joined)
        print('{} ({})'.format(name, ', '.join(archs)))
        for library in library_names(platform):
            print('    dist/{}/{}'.format(platform.lib_dir, library))
        if platform.notes:
            print('    ' + platform.notes)
    print('third-party sources fetched into it:')
    for path in SKIA_DEPS:
        print('    ' + path)


def resolve_archs(
        platform_name: str, platform: Platform,
        asked: Sequence[str]) -> list[tuple[str, tuple[str, ...]]]:
    # [(name installed under, architectures built for it)]
    def one(arch: str) -> tuple[str, tuple[str, ...]]:
        if arch == platform.joined and arch:
            return arch, tuple(platform.cpus)
        if arch not in platform.cpus:
            known = list(platform.cpus)
            if platform.joined:
                known.insert(0, platform.joined)
            raise DependencyError(
                'unknown {} architecture {} (known: {})'.format(
                    platform_name, arch, ', '.join(known)))
        return arch, (arch,)

    if asked:
        asked = list(dict.fromkeys(asked))
        if len(asked) > 1 and '{arch}' not in platform.lib_dir:
            raise DependencyError(
                '{} libraries of every architecture share dist/{}: one '
                '--arch per --deps-root{}'.format(
                    platform_name, platform.lib_dir,
                    ' (or --arch {})'.format(platform.joined)
                    if platform.joined else ''))
        return [one(arch) for arch in asked]
    if platform.joined:
        return [one(platform.joined)]
    if '{arch}' in platform.lib_dir:
        # Each architecture has its own directory: take them all.
        return [one(arch) for arch in platform.cpus]
    if len(platform.cpus) == 1:
        return [one(next(iter(platform.cpus)))]
    return [one(common.host_arch())]


def main(argv: Sequence[str] | None = None) -> int:
    project_root = Path(__file__).resolve().parent.parent

    parser = argparse.ArgumentParser(
        description='Build Skia for the Kivy Vulkan backend.')
    parser.add_argument(
        '--platform', choices=sorted(PLATFORMS),
        help='target platform (default: this machine\'s)')
    parser.add_argument(
        '--arch', action='append', default=[],
        help='target architecture, may be repeated where each has its own '
             'directory (default: universal on macOS; elsewhere this '
             'machine\'s, or every one)')
    parser.add_argument(
        '--deps-root', default=os.environ.get('KIVY_DEPS_ROOT'),
        help='where dist/ is made (default: $KIVY_DEPS_ROOT, else '
             'kivy-dependencies beside tools)')
    parser.add_argument(
        '--clean', action='store_true',
        help='remove the build tree once the library is installed')
    parser.add_argument(
        '--jobs', type=int, default=0,
        help='how many compilers at once (default: ninja\'s)')
    parser.add_argument(
        '--list', action='store_true',
        help='print what each platform takes, and exit')
    args = parser.parse_args(argv)

    if args.list:
        print_platforms()
        return 0

    try:
        platform_name = args.platform or host_platform()
        if platform_name not in PLATFORMS:
            raise DependencyError(
                'no Skia build is written for {} yet (there are: {})'.format(
                    platform_name, ', '.join(PLATFORMS)))
        platform = PLATFORMS[platform_name]
        deps_root = Path(
            args.deps_root or project_root / 'kivy-dependencies'
        ).expanduser().resolve()

        for arch, cpus in resolve_archs(platform_name, platform, args.arch):
            job = Job(
                platform_name=platform_name, platform=platform, arch=arch,
                cpus=cpus, dist=deps_root / 'dist',
                build_root=deps_root / 'build', clean=args.clean,
                jobs=args.jobs)
            log('{} {}, built from source in {}'.format(
                platform_name, arch, job.build_root / 'skia'))
            build(job)
            for path in job.copied:
                log('  ' + str(path.relative_to(deps_root)))
    except DependencyError as error:
        print('error: {}'.format(error), file=sys.stderr)
        return 1

    log('done, in {}. Next: uv sync'.format(deps_root))
    if platform.notes:
        log(platform.notes)
    if platform.skia_python:
        log('skia-python is built against this Skia with:')
        for variable in platform.skia_python:
            log('  ' + variable.format(
                dist=deps_root / 'dist',
                source=deps_root / 'build' / 'skia' / 'src'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
