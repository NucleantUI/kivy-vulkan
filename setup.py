# The extensions of kivy-vulkan. What the project is, is in pyproject.toml.
#
# They are compiled against the Kivy that is installed where this runs: its
# Cython declarations (kivy/graphics/*.pxd) and its headers. Kivy itself is
# not imported for that.
#
# What they link is looked up in ``KIVY_VULKAN_INCLUDE_DIR`` /
# ``KIVY_VULKAN_LIB_DIR`` (Skia: ``KIVY_SKIA_INCLUDE_DIR`` /
# ``KIVY_SKIA_LIB_DIR``), else in ``$KIVY_DEPS_ROOT/dist``, else in
# ``kivy-dependencies/dist`` beside this file, which is where
# ``tools/build_vulkan_dependencies.py`` and
# ``tools/build_skia_dependencies.py`` put it.
#
# A wheel holds the Vulkan driver beside the extension that opens it, and
# names no folder of the machine it was built on.
#
# What differs between platforms is in the ``PLATFORMS`` table and nowhere
# else. A platform without a row is not built yet: it needs this row, its
# file of ``vkgl/src`` (see vkgl_platform.h), its file that implements
# ``_window_vulkan_implem.h``, and its rows in the two dependency scripts.

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from Cython.Build import cythonize
from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext

ROOT: Path = Path(__file__).resolve().parent

#: The package, from this file's folder: setuptools takes no absolute path.
PACKAGE: str = 'src/kivy_vulkan'

#: The extension that holds the Vulkan layer, and opens the Vulkan driver.
VULKAN_CONTEXT: str = 'kivy_vulkan.graphics.vulkan_backend.vulkan_context'

#: The files of ``vkgl/src`` every platform compiles.
VKGL_SOURCES: tuple[str, ...] = (
    'vkgl_api.cpp', 'vkgl_context.cpp', 'vkgl_device.cpp',
    'vkgl_direct.cpp', 'vkgl_draw.cpp', 'vkgl_frame.cpp', 'vkgl_glsl.cpp',
    'vkgl_images.cpp', 'vkgl_programs.cpp', 'vkgl_spirv.cpp',
    'vkgl_surface.cpp')


@dataclass(frozen=True)
class Platform:
    #: The file of ``vkgl/src`` that holds the platform's own code.
    vkgl_source: str
    #: What the Vulkan layer links by name.
    vkgl_libraries: tuple[str, ...]
    #: What it links by path, from the dependencies' lib folder: static,
    #: and -l would prefer a dylib of the same name if one sat beside it.
    vkgl_static_libraries: tuple[str, ...]
    #: The files of that folder that have to be there.
    vkgl_needed: tuple[str, ...]
    #: The link argument that says where the drivers are looked for; ``{}``
    #: is that folder. No Vulkan library is linked: the driver is opened
    #: when Kivy starts. Built in the source tree (``uv sync``), the folder
    #: is the dependencies' lib folder, which has every driver. In a wheel
    #: it is ``vkgl_beside``, the extension's own folder, and the wheel
    #: takes the drivers of ``vkgl_shipped`` along in it.
    vkgl_rpath: str | None
    vkgl_beside: str
    vkgl_shipped: tuple[str, ...]
    #: The file that implements ``_window_vulkan_implem.h``, in
    #: ``core/window``, and what it is compiled and linked with.
    window_source: str
    window_compile_args: tuple[str, ...]
    window_link_args: tuple[str, ...]
    #: Skia's library, and what the extension that holds it needs.
    skia_library: str
    skia_compile_args: tuple[str, ...]
    skia_link_args: tuple[str, ...]
    #: The oldest system a build is for, whatever starts the build: the
    #: version, the compiler and linker argument that names it (``{}`` is
    #: the version), and the variable of the environment a wheel's tag is
    #: made from. None where a platform has no such thing.
    oldest_system: str | None
    oldest_system_arg: str | None
    oldest_system_variable: str | None


#: By ``sys.platform``.
PLATFORMS: dict[str, Platform] = {
    'darwin': Platform(
        vkgl_source='vkgl_platform_apple.cpp',
        # objc: the autorelease pools around its calls.
        vkgl_libraries=('objc',),
        vkgl_static_libraries=('libshaderc_combined.a',),
        vkgl_needed=('libMoltenVK.dylib', 'libshaderc_combined.a'),
        vkgl_rpath='-Wl,-rpath,{}',
        vkgl_beside='@loader_path',
        vkgl_shipped=('libMoltenVK.dylib',),
        window_source='_window_vulkan_macos.m',
        window_compile_args=('-fobjc-arc',),
        window_link_args=(
            '-framework', 'Cocoa',
            '-framework', 'QuartzCore',
            '-framework', 'IOKit'),
        skia_library='libskia.a',
        skia_compile_args=(),
        # What Skia's own fonts and image code call on Apple's platforms.
        skia_link_args=(
            '-framework', 'CoreFoundation',
            '-framework', 'CoreGraphics',
            '-framework', 'CoreText',
            '-framework', 'ImageIO'),
        # Skia's own oldest macOS, the newest of what is linked: no
        # extension is built for an older one, as a wheel is tagged for all
        # of them together. The argument is needed beside the variable: a
        # Python can have an older one in its own compiler flags.
        oldest_system='11.0',
        oldest_system_arg='-mmacosx-version-min={}',
        oldest_system_variable='MACOSX_DEPLOYMENT_TARGET',
    ),
}


def kivy_folder() -> Path:
    spec = importlib.util.find_spec('kivy')
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit(
            'kivy-vulkan is built against an installed Kivy, and none is '
            'installed here. Build its wheel: uv run tools/build_kivy.py')
    return Path(spec.submodule_search_locations[0])


def kivy_includes(kivy: Path) -> list[str]:
    # The same folders as kivy.get_includes().
    return [
        str(kivy / 'graphics'), str(kivy / 'tools' / 'gles_compat'),
        str(kivy / 'include')]


def dependencies(include_name: str, lib_name: str, *parts: str) -> tuple[
        Path, Path]:
    # The include and lib folders: from the two variables, else under the
    # dependencies' root.
    root = Path(os.environ.get(
        'KIVY_DEPS_ROOT', ROOT / 'kivy-dependencies')) / 'dist'
    include = Path(os.environ.get(
        include_name, root.joinpath('include', *parts))).resolve()
    lib = Path(os.environ.get(lib_name, root / 'lib')).resolve()
    return include, lib


def version(text: str) -> tuple[int, ...]:
    # '11.0' as (11, 0). () for what is no version.
    try:
        return tuple(int(part) for part in text.split('.'))
    except ValueError:
        return ()


def build_for_oldest_system(
        platform: Platform, built: list[Extension]) -> None:
    # Every extension for the platform's oldest system, or for a newer one
    # when the environment asks for that.
    oldest = platform.oldest_system
    argument = platform.oldest_system_arg
    variable = platform.oldest_system_variable
    if oldest is None or argument is None or variable is None:
        return
    asked = os.environ.get(variable, '')
    if version(asked) > version(oldest):
        oldest = asked
    for extension in built:
        extension.extra_compile_args.append(argument.format(oldest))
        extension.extra_link_args.append(argument.format(oldest))
    # What setuptools tags the wheel with.
    os.environ[variable] = oldest


def need(files: list[Path], script: str) -> None:
    missing = [str(path) for path in files if not path.exists()]
    if missing:
        raise SystemExit(
            'kivy-vulkan: not found:\n    {}\nRun: uv run tools/{}\n(it '
            'fills kivy-dependencies/dist), or set KIVY_DEPS_ROOT to where '
            'it was run.'.format('\n    '.join(missing), script))


def generate_gl_protos(kivy: Path) -> None:
    # vkgl_gl_protos.h is made from the cgl.pxd of the Kivy that is built
    # against, never kept in git.
    subprocess.run([
        sys.executable, str(ROOT / PACKAGE / 'vkgl' / 'generate_gl_protos.py'),
        str(kivy / 'graphics' / 'cgl.pxd')], check=True)


def extensions() -> list[Extension]:
    platform = PLATFORMS.get(sys.platform)
    if platform is None:
        raise SystemExit(
            'kivy-vulkan: no row for {} in PLATFORMS of setup.py'.format(
                sys.platform))
    kivy = kivy_folder()
    kivy_headers = kivy_includes(kivy)
    vkgl_include = '{}/vkgl/include'.format(PACKAGE)

    vulkan_include, vulkan_lib = dependencies(
        'KIVY_VULKAN_INCLUDE_DIR', 'KIVY_VULKAN_LIB_DIR')
    need([
        vulkan_include / 'vulkan' / 'vulkan.h',
        vulkan_include / 'volk' / 'volk.h',
        vulkan_include / 'shaderc' / 'shaderc.h',
    ] + [vulkan_lib / name for name in platform.vkgl_needed],
        'build_vulkan_dependencies.py')

    skia_include, skia_lib = dependencies(
        'KIVY_SKIA_INCLUDE_DIR', 'KIVY_SKIA_LIB_DIR', 'skia')
    skia_library = skia_lib / platform.skia_library
    # The defines Skia was built with: its classes are laid out by them.
    skia_defines = skia_library.with_suffix('.defines')
    need([
        skia_include / 'include' / 'core' / 'SkCanvas.h', skia_library,
        skia_defines], 'build_skia_dependencies.py')
    skia_macros: list[tuple[str, str | None]] = []
    for line in skia_defines.read_text().split('\n'):
        name, equals, value = line.strip().partition('=')
        if name:
            skia_macros.append((name, value if equals else None))

    generate_gl_protos(kivy)

    built = [
        # The GL implementation is compiled into this one extension; the
        # others reach it through the cdef functions vulkan_context.pxd
        # declares.
        Extension(
            VULKAN_CONTEXT,
            ['{}/graphics/vulkan_backend/vulkan_context.pyx'.format(PACKAGE)]
            + ['{}/vkgl/src/{}'.format(PACKAGE, name)
               for name in VKGL_SOURCES + (platform.vkgl_source,)],
            language='c++',
            # Kivy's headers: the GL types the layer is written in.
            include_dirs=kivy_headers + [str(vulkan_include), vkgl_include],
            libraries=list(platform.vkgl_libraries),
            extra_objects=[
                str(vulkan_lib / name)
                for name in platform.vkgl_static_libraries],
            extra_compile_args=['-std=c++17'],
            # Where its driver is looked for: BuildExtSideBySide adds it.
            extra_link_args=[],
        ),
        # Kivy's GL function table, pointed at the functions above. It has
        # Kivy's GL types and links no OpenGL.
        Extension(
            'kivy_vulkan.graphics.cgl_vulkan',
            ['{}/graphics/cgl_vulkan.pyx'.format(PACKAGE)],
            include_dirs=kivy_headers,
        ),
        # Instructions drawn with Vulkan itself. It has the types of the
        # direct part's header and links nothing: its functions come as a
        # table from vulkan_context.
        Extension(
            'kivy_vulkan.graphics.vk_instructions',
            ['{}/graphics/vk_instructions.pyx'.format(PACKAGE)],
            include_dirs=kivy_headers + [vkgl_include],
        ),
        # The clock's wait for the display. It has the types of Kivy's
        # clock and links nothing.
        Extension(
            'kivy_vulkan.clock',
            ['{}/clock.pyx'.format(PACKAGE)],
        ),
        # The native window. It links nothing of Vulkan: the surface is
        # made by vulkan_context, from the address of what the window gives.
        Extension(
            'kivy_vulkan.core.window._window_vulkan',
            ['{}/core/window/_window_vulkan.pyx'.format(PACKAGE),
             '{}/core/window/{}'.format(PACKAGE, platform.window_source)],
            extra_compile_args=list(platform.window_compile_args),
            extra_link_args=list(platform.window_link_args),
        ),
        # Skia, static, drawing into the textures and targets of the Vulkan
        # layer whose device it shares.
        Extension(
            'kivy_vulkan.skia._skia',
            ['{}/skia/_skia.pyx'.format(PACKAGE),
             '{}/skia/skia_implem.cpp'.format(PACKAGE)],
            language='c++',
            # The Vulkan headers Skia's own include.
            include_dirs=kivy_headers + [
                str(skia_include), str(vulkan_include), vkgl_include],
            # Named by its path: static, and nothing else may be picked.
            extra_objects=[str(skia_library)],
            define_macros=skia_macros,
            extra_compile_args=['-std=c++17'] + list(
                platform.skia_compile_args),
            extra_link_args=list(platform.skia_link_args),
        ),
        # The instruction that hands a surface of Skia's to Python. It
        # has no Skia of its own: the surface comes from the extension
        # above.
        Extension(
            'kivy_vulkan.graphics.skia_instructions',
            ['{}/graphics/skia_instructions.pyx'.format(PACKAGE)],
            include_dirs=kivy_headers + [vkgl_include],
        ),
    ]
    build_for_oldest_system(platform, built)
    return built


def cythonized() -> list[Extension]:
    kivy = kivy_folder()
    return cythonize(
        extensions(),
        # Our own declarations, then Kivy's .pxi files.
        include_path=['src'] + kivy_includes(kivy),
        # As Kivy compiles its own files.
        compiler_directives={
            'c_string_encoding': 'utf-8',
            'language_level': 3,
        })


class BuildExtSideBySide(build_ext):
    # setuptools compiles the files of an extension one after the other, and
    # the build `uv sync` asks for keeps no object file: every change
    # compiles all of them. Here each file is a job of its own, and so is
    # each extension.

    def finalize_options(self) -> None:
        super().finalize_options()
        if self.parallel is None:
            self.parallel = os.cpu_count() or 1

    def build_extensions(self) -> None:
        compile_files = self.compiler.compile

        def side_by_side(
                sources: list[str], *args: Any, **kwargs: Any) -> list[str]:
            def compile_one(source: str) -> list[str]:
                return compile_files([source], *args, **kwargs)

            if len(sources) < 2:
                return compile_files(sources, *args, **kwargs)
            with ThreadPoolExecutor(os.cpu_count() or 1) as pool:
                # In the order of the sources, as compile() gives them.
                return [
                    built for objects in pool.map(compile_one, sources)
                    for built in objects]

        self.compiler.compile = side_by_side

        platform = PLATFORMS[sys.platform]
        _, vulkan_lib = dependencies(
            'KIVY_VULKAN_INCLUDE_DIR', 'KIVY_VULKAN_LIB_DIR')
        # `uv sync` builds for the source tree without --inplace: setuptools
        # says so with editable_mode.
        in_tree = bool(self.inplace or self.editable_mode)
        if platform.vkgl_rpath:
            drivers = str(vulkan_lib) if in_tree else platform.vkgl_beside
            for extension in self.extensions:
                if extension.name == VULKAN_CONTEXT:
                    extension.extra_link_args.append(
                        platform.vkgl_rpath.format(drivers))
        super().build_extensions()
        if not in_tree:
            beside = Path(self.get_ext_fullpath(VULKAN_CONTEXT)).parent
            for name in platform.vkgl_shipped:
                shutil.copy2(vulkan_lib / name, beside / name)


setup(ext_modules=cythonized(), cmdclass={'build_ext': BuildExtSideBySide})
