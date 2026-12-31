"""End-to-end tests that need the real native renderer.

Skipped automatically when no ``vgm2wav`` is discoverable, so the suite stays
green on machines that have not built one. Build one with
``python scripts/build_vgm2wav.py`` and export ``$NESMDB_VGM2WAV``.
"""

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
