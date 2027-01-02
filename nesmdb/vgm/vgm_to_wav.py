"""WAV rendering via the native ``vgm2wav`` renderer.

Importing this module never requires the renderer to be present; discovery
happens per call.  See :mod:`nesmdb.renderer`.
"""

import os
import subprocess
import tempfile

import numpy as np
from scipy.io.wavfile import read as wavread, write as wavwrite

from nesmdb.renderer import RendererNotFound, find_renderer

__all__ = ['vgm_to_wav', 'load_vgmwav', 'save_vgmwav', 'RendererNotFound']


def load_vgmwav(wav_fp):
  """Read a 44.1 kHz WAV file and return mono ``float32`` in ``[-1, 1]``."""
  fs, wav = wavread(wav_fp)
  assert fs == 44100
  if wav.ndim == 2:
    wav = wav[:, 0]
  wav = wav.astype(np.float32)
  wav /= 32767.
  return wav


def save_vgmwav(wav_fp, wav):
  """Write mono float audio to a 16-bit 44.1 kHz WAV file."""
  # NOTE: the original multiplied in place, mutating the caller's array.
  # The bytes written are identical; only the side effect is gone.
  wav = wav * 32767.
  wav = np.clip(wav, -32768., 32767.)
  wav = wav.astype(np.int16)
  wavwrite(wav_fp, 44100, wav)


def vgm_to_wav(vgm, renderer=None):
  """Render VGM ``bytes`` to mono ``float32`` audio at 44.1 kHz.

  ``renderer`` optionally names the ``vgm2wav`` executable to use; by
  default it is discovered as described in :mod:`nesmdb.renderer`.

  Raises :class:`nesmdb.renderer.RendererNotFound` if no renderer is
  available, and ``RuntimeError`` if the renderer fails.
  """
  bin_fp = find_renderer(renderer)

  # NOTE: a TemporaryDirectory is used rather than NamedTemporaryFile because
  # Windows forbids a second open handle on an already-open temporary file,
  # and the renderer needs to open both paths itself.
  with tempfile.TemporaryDirectory(prefix='nesmdb-') as tmp_dir:
    vgm_fp = os.path.join(tmp_dir, 'in.vgm')
    wav_fp = os.path.join(tmp_dir, 'out.wav')

    with open(vgm_fp, 'wb') as f:
      f.write(vgm)

    # NOTE: argument list, not a split() of a format string, so that paths
    # containing spaces survive.
    args, cwd = [bin_fp, '--loop-count', '1', vgm_fp, wav_fp], None
    if os.name == 'nt':
      # VGMPlay opens files through the ANSI code page, so it cannot reach a
      # temporary directory whose path has characters outside it (e.g. a
      # Japanese user name on an English system). Python's process creation is
      # Unicode throughout: start the renderer inside the directory and pass
      # bare file names.
      args = [os.path.abspath(bin_fp), '--loop-count', '1',
              os.path.basename(vgm_fp), os.path.basename(wav_fp)]
      cwd = tmp_dir
    proc = subprocess.run(
        args,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE)
    if proc.returncode != 0:
      code = str(proc.returncode)
      if os.name == 'nt' and proc.returncode > 0xffff:
        # A crash: show the NTSTATUS the way Windows documents it.
        code += ' (0x{:08X})'.format(proc.returncode)
      raise RuntimeError(
          'Invalid return code {} from {}: {}'.format(
              code, bin_fp,
              proc.stderr.decode('utf-8', 'replace').strip()))

    if not os.path.isfile(wav_fp):
      raise RuntimeError(
          '{} exited cleanly but wrote no output'.format(bin_fp))

    return load_vgmwav(wav_fp)
