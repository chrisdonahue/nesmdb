"""Helpers shared by the command-line entry points."""

import glob
import os


def expand_globs(fps):
  """Expand ``*`` and ``?`` in file arguments, on Windows only.

  POSIX shells expand wildcards before a program starts. ``cmd`` and
  PowerShell pass them through literally, so there
  ``nesmdb_convert vgm_to_wav --out_dir wav *.vgm`` has to be expanded here.
  A pattern that matches nothing is kept, as POSIX shells do, and so is
  reported as a missing file.
  """
  if os.name != 'nt':
    return fps
  out = []
  for fp in fps:
    # '*' and '?' cannot occur in a Windows file name, so this is never
    # ambiguous. '[' can, so it is matched literally.
    matches = []
    if '*' in fp or '?' in fp:
      matches = sorted(glob.glob(fp.replace('[', '[[]')))
    out.extend(matches or [fp])
  return out
