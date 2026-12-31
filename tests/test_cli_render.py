"""Every documented WAV conversion path, end to end, through the CLI.

These are the `*_to_wav` entries of `nesmdb_convert` plus the equivalent
`nesmdb.convert` functions the README documents. Skipped when no native
renderer is available.
"""

import os

import numpy as np
import pytest
from scipy.io.wavfile import read as wavread

import synth
from nesmdb import renderer, serialize
from nesmdb.convert import main

try:
  _RENDERER = renderer.find_renderer()
except renderer.RendererNotFound:
  _RENDERER = None

pytestmark = pytest.mark.skipif(
    _RENDERER is None,
    reason='no native vgm2wav renderer found; see scripts/build_vgm2wav.py')


def run(args):
  return main([str(a) for a in args])


def read_wav(path):
  fs, wav = wavread(str(path))
  assert fs == 44100
  return wav


@pytest.fixture
def song(tmp_path):
  """A four-note VGM on disk, plus every intermediate format beside it."""
  fp = tmp_path / 'song.vgm'
  fp.write_bytes(synth.build_vgm(synth.score_melody_commands()))
  assert run(['vgm_to_ndr', str(fp)]) == 0
  assert run(['vgm_to_ndf', str(fp)]) == 0
  assert run(['vgm_to_nlm', str(fp)]) == 0
  assert run(['ndf_to_exprsco', str(tmp_path / 'song.ndf.pkl'),
              '--ndf_to_exprsco_rate', '24']) == 0
  assert run(['exprsco_to_seprsco', str(tmp_path / 'song.exprsco.pkl')]) == 0
  assert run(['exprsco_to_blndsco', str(tmp_path / 'song.exprsco.pkl')]) == 0
  assert run(['ndf_to_midi', str(tmp_path / 'song.ndf.pkl')]) == 0
  return tmp_path


@pytest.mark.parametrize('conversion,source,output', [
    ('vgm_to_wav', 'song.vgm', 'song.wav'),
    ('ndr_to_wav', 'song.ndr.pkl', 'song.wav'),
    ('ndf_to_wav', 'song.ndf.pkl', 'song.wav'),
    ('nlm_to_wav', 'song.nlm.pkl', 'song.wav'),
    ('exprsco_to_wav', 'song.exprsco.pkl', 'song.exprsco.wav'),
    ('seprsco_to_wav', 'song.seprsco.pkl', 'song.seprsco.wav'),
    ('blndsco_to_wav', 'song.blndsco.pkl', 'song.blndsco.wav'),
])
def test_wav_conversion_paths(song, conversion, source, output):
  assert run([conversion, str(song / source)]) == 0
  wav = read_wav(song / output)
  assert wav.dtype == np.int16
  assert wav.ndim == 1
  assert len(wav) > 0
  assert np.abs(wav).max() > 0, 'rendered silence'


def test_midi_to_wav_path(song):
  pytest.importorskip('pretty_midi')
  assert run(['midi_to_wav', str(song / 'song.mid'),
              '--midi_to_wav_rate', '100']) == 0
  wav = read_wav(song / 'song.mid.wav')
  assert wav.dtype == np.int16
  assert np.abs(wav).max() > 0


def test_readme_midi_to_wav_example(song):
  """The exact call the README documents."""
  pytest.importorskip('pretty_midi')
  from nesmdb.convert import midi_to_wav
  with open(song / 'song.mid', 'rb') as f:
    mid = f.read()
  wav = midi_to_wav(mid, midi_to_wav_rate=100)
  assert wav.dtype == np.float32
  assert wav.ndim == 1
  assert np.abs(wav).max() > 0


def test_readme_exprsco_to_wav_example(song):
  """The exact call the README documents, loading via nesmdb.serialize."""
  from nesmdb.convert import exprsco_to_wav
  with open(song / 'song.exprsco.pkl', 'rb') as f:
    exprsco = serialize.load(f)
  wav = exprsco_to_wav(exprsco)
  assert wav.dtype == np.float32
  assert np.abs(wav).max() > 0


def test_batch_wav_rendering(tmp_path):
  for name in ['a.vgm', 'b.vgm']:
    (tmp_path / name).write_bytes(
        synth.build_vgm(synth.score_melody_commands(samples_per_note=2205)))
  out = tmp_path / 'wav'
  assert run(['vgm_to_wav', str(tmp_path / 'a.vgm'), str(tmp_path / 'b.vgm'),
              '--out_dir', str(out)]) == 0
  assert sorted(os.listdir(out)) == ['a.wav', 'b.wav']
  for name in ['a.wav', 'b.wav']:
    assert np.abs(read_wav(out / name)).max() > 0


def test_lossless_paths_render_identically(song):
  """vgm, ndr, ndf and nlm all describe the same audio for this fixture."""
  rendered = {}
  for conversion, source in [('vgm_to_wav', 'song.vgm'),
                             ('ndr_to_wav', 'song.ndr.pkl'),
                             ('ndf_to_wav', 'song.ndf.pkl')]:
    assert run([conversion, str(song / source), '--out_dir',
                str(song / conversion)]) == 0
    out_dir = song / conversion
    name, = os.listdir(out_dir)
    rendered[conversion] = read_wav(out_dir / name)

  reference = rendered['vgm_to_wav']
  for name, wav in rendered.items():
    assert np.array_equal(wav, reference), name
