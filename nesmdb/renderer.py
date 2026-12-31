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

Every candidate must be an existing file with the execute bit set; a
candidate that is configured but unusable raises :class:`RendererNotFound`
rather than being silently skipped, so a typo in ``$VGMTOWAV`` is reported
instead of falling through to a different binary.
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

#: Name looked up on ``$PATH`` and next to the installed package.
EXECUTABLE_NAME = 'vgm2wav'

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
  path = os.fspath(path)
  _check_usable(path, 'nesmdb.renderer.set_renderer')
  _OVERRIDE = path
  return _OVERRIDE


def get_renderer():
  """Return the process-wide override set by :func:`set_renderer`, if any."""
  return _OVERRIDE


def _check_usable(path, source):
  if not os.path.isfile(path):
    raise RendererNotFound(
        '{} specifies {!r}, which does not exist'.format(source, path))
  if not os.access(path, os.X_OK):
    raise RendererNotFound(
        '{} specifies {!r}, which is not executable'.format(source, path))


def _package_candidate():
  """Legacy install location: ``vgm2wav`` beside ``nesmdb/__init__.py``."""
  return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      EXECUTABLE_NAME)


def find_renderer(renderer=None):
  """Resolve a ``vgm2wav`` path, or raise :class:`RendererNotFound`.

  ``renderer`` is the optional per-call override (step 1 above).
  """
  if renderer is not None:
    renderer = os.fspath(renderer)
    _check_usable(renderer, 'renderer argument')
    return renderer

  if _OVERRIDE is not None:
    _check_usable(_OVERRIDE, 'nesmdb.renderer.set_renderer')
    return _OVERRIDE

  for var in ENV_VARS:
    value = os.environ.get(var)
    if value:
      _check_usable(value, '${}'.format(var))
      return value

  candidate = _package_candidate()
  if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
    return candidate

  on_path = shutil.which(EXECUTABLE_NAME)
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
      len(ENV_VARS) + 3, shutil.which(EXECUTABLE_NAME) or '<not found>'))
  try:
    lines.append('  => resolved: {}'.format(find_renderer()))
  except RendererNotFound as e:
    lines.append('  => unresolved: {}'.format(e))
  return '\n'.join(lines)
