"""Discovery of the native VGM -> WAV renderer (``vgm2wav``).

NES-MDB renders audio by shelling out to ``vgm2wav``, a small driver built
from VGMPlay's NES APU emulation.  Building that C program is deliberately
*not* part of installing this Python package (see ``scripts/build_vgm2wav.py``
and the README's "Native renderer" section), so importing ``nesmdb``
never requires it and
every non-rendering conversion works without it.

Discovery order (first hit wins)
--------------------------------
1. An executable passed explicitly to the conversion call, e.g.
   ``nesmdb.vgm.vgm_to_wav(vgm, renderer='/path/to/vgm2wav')``.
2. A process-wide override set with :func:`set_renderer`.
3. ``$NESMDB_VGM2WAV``.
4. ``$VGMTOWAV`` -- the variable the original package documented; still
   honoured.
5. ``vgm2wav`` sitting next to the installed ``nesmdb`` package, which is
   where the original ``setup.py`` deposited the binary it compiled.
6. ``vgm2wav`` on ``$PATH``.

On Windows the program is called ``vgm2wav.exe``. Steps 5 and 6 look for that
name, and a path configured in steps 1-4 may omit the ``.exe``.

Every candidate must be an existing, executable file -- the execute bit on
POSIX, a real Windows program or batch file on Windows; a candidate that is
configured but unusable raises :class:`RendererNotFound` rather than being
silently skipped, so a typo in ``$VGMTOWAV`` is reported instead of falling
through to a different binary.
"""

import os
import shutil

__all__ = [
    'RendererNotFound',
    'ENV_VARS',
    'EXECUTABLE_NAME',
    'set_renderer',
    'get_renderer',
    'find_renderer',
    'describe_discovery',
]


class RendererNotFound(Exception):
  """No usable ``vgm2wav`` executable could be located."""


#: Environment variables consulted, in order.
ENV_VARS = ('NESMDB_VGM2WAV', 'VGMTOWAV')

#: Name looked up on ``$PATH`` and next to the installed package. On Windows
#: a program suffix is added; see ``_WINDOWS_SUFFIXES``.
EXECUTABLE_NAME = 'vgm2wav'

_IS_WINDOWS = os.name == 'nt'

#: What CreateProcess can start, in lookup order. Deliberately not
#: ``%PATHEXT%``, which also lists script types (``.PY``, ``.JS``) that only a
#: shell can launch.
_WINDOWS_SUFFIXES = ('.exe', '.com', '.bat', '.cmd')

_OVERRIDE = None


def set_renderer(path):
  """Set (or clear, with ``None``) a process-wide renderer path.

  The path is validated immediately so that misconfiguration surfaces at
  the point of configuration rather than at the first render.
  """
  global _OVERRIDE
  if path is None:
    _OVERRIDE = None
    return None
  _OVERRIDE = _check_usable(os.fspath(path), 'nesmdb.renderer.set_renderer')
  return _OVERRIDE


def get_renderer():
  """Return the process-wide override set by :func:`set_renderer`, if any."""
  return _OVERRIDE


def _is_executable(path):
  """True if the operating system could start ``path`` as a program.

  Windows has no execute bit: ``os.access(path, os.X_OK)`` is true there for
  every readable file, so a text file or a Linux build of ``vgm2wav`` would
  pass and then fail at launch with ``WinError 193``. Look at what the file
  is instead: a batch file, or an image with the ``MZ`` signature.
  """
  if not _IS_WINDOWS:
    return os.access(path, os.X_OK)
  if path.lower().endswith(('.bat', '.cmd')):
    return True
  try:
    with open(path, 'rb') as f:
      return f.read(2) == b'MZ'
  except OSError:
    return False


def _check_usable(path, source):
  """Return the usable form of ``path``, or raise :class:`RendererNotFound`.

  The result differs from ``path`` only on Windows, where ``.exe`` is supplied
  if it was left off.
  """
  if _IS_WINDOWS and not (os.path.isfile(path) and _is_executable(path)):
    with_suffix = path + '.exe'
    if os.path.isfile(with_suffix) and _is_executable(with_suffix):
      return with_suffix
  if not os.path.isfile(path):
    raise RendererNotFound(
        '{} specifies {!r}, which does not exist'.format(source, path))
  if not _is_executable(path):
    raise RendererNotFound(
        '{} specifies {!r}, which is not executable{}'.format(
            source, path,
            ' (not a Windows program)' if _IS_WINDOWS else ''))
  return path


def _package_candidate():
  """Legacy install location: ``vgm2wav`` beside ``nesmdb/__init__.py``."""
  return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      EXECUTABLE_NAME + ('.exe' if _IS_WINDOWS else ''))


def _find_on_path():
  """``vgm2wav`` on ``$PATH``, or None.

  On Windows ``shutil.which`` searches the current directory before
  ``%PATH%``, so rendering from an untrusted folder could run a
  ``vgm2wav.exe`` that happens to be in it. Only ``%PATH%`` is searched here.
  """
  if not _IS_WINDOWS:
    return shutil.which(EXECUTABLE_NAME)
  for directory in os.environ.get('PATH', '').split(os.pathsep):
    directory = directory.strip('"')
    if not directory:
      continue
    for suffix in _WINDOWS_SUFFIXES:
      candidate = os.path.join(directory, EXECUTABLE_NAME + suffix)
      if os.path.isfile(candidate) and _is_executable(candidate):
        return candidate
  return None


def find_renderer(renderer=None):
  """Resolve a ``vgm2wav`` path, or raise :class:`RendererNotFound`.

  ``renderer`` is the optional per-call override (step 1 above).
  """
  if renderer is not None:
    return _check_usable(os.fspath(renderer), 'renderer argument')

  if _OVERRIDE is not None:
    return _check_usable(_OVERRIDE, 'nesmdb.renderer.set_renderer')

  for var in ENV_VARS:
    value = os.environ.get(var)
    if value:
      return _check_usable(value, '${}'.format(var))

  candidate = _package_candidate()
  if os.path.isfile(candidate) and _is_executable(candidate):
    return candidate

  on_path = _find_on_path()
  if on_path is not None:
    return on_path

  raise RendererNotFound(
      'Could not find a {name} executable. Build one with '
      '`python scripts/build_vgm2wav.py`, then either put it on $PATH or '
      'point ${env} at it. Searched: {searched}.'.format(
          name=EXECUTABLE_NAME,
          env=ENV_VARS[0],
          searched=', '.join(
              ['${}'.format(v) for v in ENV_VARS]
              + [candidate, '$PATH'])))


def describe_discovery():
  """Return a human-readable report of what discovery currently resolves to.

  Useful for ``--help``-style diagnostics and for tests; never raises.
  """
  lines = ['vgm2wav discovery:']
  lines.append('  1. set_renderer(): {}'.format(_OVERRIDE or '<unset>'))
  for n, var in enumerate(ENV_VARS, start=2):
    lines.append('  {}. ${}: {}'.format(n, var, os.environ.get(var) or '<unset>'))
  candidate = _package_candidate()
  lines.append('  {}. packaged: {} ({})'.format(
      len(ENV_VARS) + 2, candidate,
      'present' if os.path.isfile(candidate) else 'absent'))
  lines.append('  {}. $PATH: {}'.format(
      len(ENV_VARS) + 3, _find_on_path() or '<not found>'))
  try:
    lines.append('  => resolved: {}'.format(find_renderer()))
  except RendererNotFound as e:
    lines.append('  => unresolved: {}'.format(e))
  return '\n'.join(lines)
