"""End-to-end tests that need the real native renderer.

Skipped automatically when no ``vgm2wav`` is discoverable, so the suite stays
green on machines that have not built one. Build one with
``python scripts/build_vgm2wav.py`` and export ``$NESMDB_VGM2WAV``.
"""

import os
import shutil
import tempfile

import numpy as np
import pytest

import synth
from nesmdb import renderer
from nesmdb.vgm import ndr_to_vgm, vgm_to_ndr, vgm_to_wav

try:
  _RENDERER = renderer.find_renderer()
except renderer.RendererNotFound:
  _RENDERER = None

pytestmark = pytest.mark.skipif(
    _RENDERER is None,
    reason='no native vgm2wav renderer found; see scripts/build_vgm2wav.py')


@pytest.fixture(scope='module')
def melody():
  return synth.build_vgm(synth.score_melody_commands())


@pytest.fixture(scope='module')
def distances(melody):
  """Log-Mel spectrogram distance for a round trip through each format."""
  pytest.importorskip('librosa')
  import nesmdb.cycle as cycle
  out = {}
  for rep, kwargs in [
      ('ndr', {}), ('ndf', {}), ('nlm', {}), ('rawsco', {}),
      ('exprsco', {'score_rate': 24.}),
      ('seprsco', {'score_rate': 24.}),
      ('blndsco', {'score_rate': 24.}),
      ('midi', {'score_rate': 24.}),
  ]:
    cycled = cycle.vgm_cycle(melody, rep, **kwargs)
    out[rep] = cycle.vgm_dist(melody, cycled)[0]
  return out


class TestNativeRendering:
  def test_renders_the_expected_number_of_samples(self, melody):
    wav = vgm_to_wav(melody)
    expected = 4 * 5512
    # VGMPlay emits one sample fewer than the nominal total at the tail.
    assert abs(len(wav) - expected) <= 1

  def test_output_is_mono_float32_in_range(self, melody):
    wav = vgm_to_wav(melody)
    assert wav.dtype == np.float32
    assert wav.ndim == 1
    assert np.all(np.abs(wav) <= 1.0)

  def test_audio_is_not_silent(self, melody):
    wav = vgm_to_wav(melody)
    assert float(np.sqrt((wav ** 2).mean())) > 1e-3

  def test_rendering_is_deterministic(self, melody):
    assert np.array_equal(vgm_to_wav(melody), vgm_to_wav(melody))

  def test_silence_renders_as_silence(self):
    vgm = synth.build_vgm([synth.apu(0x15, 0x00), synth.wait(4410)])
    wav = vgm_to_wav(vgm)
    assert float(np.abs(wav).max()) == 0.0

  def test_muting_a_channel_changes_the_audio(self, melody):
    from nesmdb.vgm import vgm_simplify
    muted, _ = vgm_simplify(melody, nop1=True)
    assert float(np.abs(vgm_to_wav(muted)).max()) == 0.0
    assert float(np.abs(vgm_to_wav(melody)).max()) > 0.0

  def test_pitch_is_audible_at_the_expected_frequency(self):
    """Render a sustained A4 and check the fundamental lands near 440 Hz."""
    vgm = synth.build_vgm([
        synth.apu(0x17, 0x40), synth.apu(0x15, 0x01),
        synth.apu(0x00, 0xbf), synth.apu(0x01, 0x08),
        synth.apu(0x02, 0xfd), synth.apu(0x03, 0x08),
        synth.wait(44100),
    ])
    wav = vgm_to_wav(vgm)
    spectrum = np.abs(np.fft.rfft(wav - wav.mean()))
    freqs = np.fft.rfftfreq(len(wav), 1 / 44100.)
    peak = freqs[int(np.argmax(spectrum))]
    assert 435 < peak < 445, peak

  def test_round_tripped_vgm_renders_identically(self, melody):
    again = ndr_to_vgm(vgm_to_ndr(melody))
    assert np.array_equal(vgm_to_wav(melody), vgm_to_wav(again))


class TestPathsAndBadInput:
  def test_temporary_directory_outside_the_ansi_code_page(
      self, melody, tmp_path, monkeypatch):
    """Regression: VGMPlay opens files through Windows' ANSI code page."""
    reference = vgm_to_wav(melody)
    odd = tmp_path / 'tmp \u00e9 \u65e5\u672c'
    odd.mkdir()
    monkeypatch.setattr(tempfile, 'tempdir', str(odd))
    assert np.array_equal(vgm_to_wav(melody), reference)
    assert os.listdir(odd) == []

  def test_renderer_in_a_spaced_non_ascii_directory(self, melody, tmp_path):
    folder = tmp_path / 'my tools \u65e5\u672c'
    folder.mkdir()
    binary = str(folder / os.path.basename(_RENDERER))
    shutil.copy2(_RENDERER, binary)
    assert np.array_equal(vgm_to_wav(melody, renderer=binary),
                          vgm_to_wav(melody))

  @pytest.mark.parametrize('data', [b'', b'not a vgm' * 100],
                           ids=['empty', 'garbage'])
  def test_input_that_is_not_a_vgm(self, data):
    with pytest.raises(RuntimeError, match='failed to open vgm_file'):
      vgm_to_wav(data)

  def test_stream_cut_short_still_renders_what_is_there(self, melody):
    full = vgm_to_wav(melody)
    cut = vgm_to_wav(melody[:-20])
    assert 0 < len(cut) < len(full)


def _peak_hz(wav):
  """Fundamental via a Hann-windowed FFT with parabolic peak interpolation."""
  x = (wav - wav.mean()) * np.hanning(len(wav))
  spectrum = np.abs(np.fft.rfft(x))
  k = int(np.argmax(spectrum[1:])) + 1
  a, b, c = np.log(spectrum[k - 1:k + 2] + 1e-30)
  return (k + 0.5 * (a - c) / (a - 2 * b + c)) * 44100. / len(wav)


def _tone(channel, timer, clock):
  lo, hi = timer & 0xff, (timer >> 8) | 0x08
  regs = {
      'p1': [(0x15, 0x01), (0x00, 0xbf), (0x01, 0x08), (0x02, lo), (0x03, hi)],
      'p2': [(0x15, 0x02), (0x04, 0xbf), (0x05, 0x08), (0x06, lo), (0x07, hi)],
      'tr': [(0x15, 0x04), (0x08, 0xff), (0x0a, lo), (0x0b, hi)],
  }[channel]
  return synth.build_vgm(
      [synth.apu(0x17, 0x40)] + [synth.apu(r, v) for r, v in regs]
      + [synth.wait(44100)], clock=clock)


class TestRenderingAccuracy:
  """Pitch, timing and channel isolation, independent of host platform."""

  @pytest.mark.parametrize('clock', [synth.NTSC_CLOCK, synth.PAL_CLOCK],
                           ids=['ntsc', 'pal'])
  @pytest.mark.parametrize('channel', ['p1', 'p2', 'tr'])
  @pytest.mark.parametrize('timer', [0x07e, 0x1ab, 0x3f8])
  def test_pitch_matches_the_apu_timer_formula(self, channel, timer, clock):
    # Pulse: f = clock / (16 (t + 1)); triangle is a 32-step sequencer.
    divider = 32 if channel == 'tr' else 16
    expected = clock / (divider * (timer + 1))
    measured = _peak_hz(vgm_to_wav(_tone(channel, timer, clock)))
    assert abs(1200 * np.log2(measured / expected)) < 2.0, measured

  @pytest.mark.parametrize('waits, nsamps', [
      ([synth.wait(1000)], 1000),
      ([synth.wait_ntsc_frame()] * 3, 3 * 735),
      ([synth.wait_pal_frame()] * 2, 2 * 882),
      ([synth.wait_short(16), synth.wait_short(7), synth.wait_short(1)], 24),
  ], ids=['0x61', '0x62', '0x63', '0x7n'])
  def test_wait_commands_delay_onset_by_exactly_their_length(
      self, waits, nsamps):
    def onset(pre):
      wav = vgm_to_wav(synth.build_vgm(
          [synth.apu(0x17, 0x40), synth.apu(0x15, 0x01),
           synth.apu(0x00, 0xbf), synth.apu(0x01, 0x08)] + pre
          + [synth.apu(0x02, 0xfd), synth.apu(0x03, 0x08), synth.wait(4410)]))
      return int(np.argmax(np.abs(wav) > 0))
    # Compared against an undelayed onset so the emulator's fixed output
    # latency cancels out. One sample of slack: the APU clock runs ~40.58
    # cycles per output sample, so the first audible sample can land one
    # sample either side depending on where the write falls in that phase.
    assert abs(onset(waits) - onset([]) - nsamps) <= 1

  def test_muting_isolates_a_channel_exactly(self):
    """Pulse 1 soloed out of a four-channel mix renders byte-identically to
    a stream that only ever wrote pulse 1."""
    from nesmdb.vgm import vgm_simplify
    full = synth.build_vgm(synth.all_channel_commands(include_filtered=False))
    solo, _ = vgm_simplify(full, nop2=True, notr=True, nono=True)
    only = synth.build_vgm([
        synth.apu(0x17, 0x40), synth.apu(0x15, 0x1f),
        synth.apu(0x00, 0x9f), synth.apu(0x01, 0x08),
        synth.apu(0x02, 0xc9), synth.apu(0x03, 0x08),
        synth.wait(4410), synth.apu(0x15, 0x00), synth.wait(441)])
    only, _ = vgm_simplify(only)
    assert np.array_equal(vgm_to_wav(solo), vgm_to_wav(only))

  @pytest.mark.parametrize('keep', ['p1', 'p2', 'tr', 'no'])
  def test_every_channel_is_audible_alone(self, keep):
    from nesmdb.vgm import vgm_simplify
    flags = {'p1': 'nop1', 'p2': 'nop2', 'tr': 'notr', 'no': 'nono'}
    full = synth.build_vgm(synth.all_channel_commands(include_filtered=False))
    solo, _ = vgm_simplify(
        full, **{f: True for c, f in flags.items() if c != keep})
    assert float(np.abs(vgm_to_wav(solo)).max()) > 0.0


class TestCycleDistance:
  """Round-trip fidelity, measured the way the upstream suite measured it.

  Upstream asserted numeric distance bands against five bundled commercial
  NES recordings. Those files are not used here, so the *intent* is retained
  with a synthetic fixture: lossless representations must be bit-exact, and
  lossy ones must be ordered by how much information they discard.
  """

  @pytest.mark.parametrize('rep', ['ndr', 'ndf', 'nlm', 'rawsco'])
  def test_lossless_representations_are_bit_exact(self, rep, distances):
    """ndr/ndf/nlm are lossless by construction.

    rawsco is lossless only for material it can represent: this fixture uses
    constant volume, no sweep and no envelope, so the per-sample timer /
    volume / duty triple captures it exactly. Scores with envelopes, sweeps
    or DMC are not expected to reach 0.
    """
    assert distances[rep] == 0.0

  @pytest.mark.parametrize('rep', ['exprsco', 'seprsco', 'blndsco', 'midi'])
  def test_downsampled_scores_lose_information(self, rep, distances):
    assert distances[rep] > 0.0

  def test_lossiness_is_ordered(self, distances):
    # exprsco keeps velocity and timbre; seprsco drops both, which costs much
    # more than the 24 frames/s quantisation on its own.
    assert distances['exprsco'] < distances['seprsco']
    assert distances['exprsco'] < distances['blndsco']

  def test_midi_is_an_exact_container_for_exprsco(self, distances):
    assert distances['midi'] == distances['exprsco']

  def test_blending_a_single_voice_is_a_no_op(self, distances):
    # Only pulse 1 sounds in this fixture, so collapsing the three melodic
    # voices costs nothing beyond what seprsco already discarded.
    assert distances['blndsco'] == distances['seprsco']

  def test_wav_shapes_align(self, melody):
    pytest.importorskip('librosa')
    import nesmdb.cycle as cycle
    cycled = cycle.vgm_cycle(melody, 'ndf')
    _, a, b = cycle.vgm_dist(melody, cycled)
    assert a.shape == b.shape
