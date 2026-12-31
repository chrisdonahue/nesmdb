"""Score formats: dimensions, dtypes, pitch mapping and dependency regressions."""

import numpy as np
import pytest

import synth
from nesmdb.score import (
    blndsco_to_exprsco, exprsco_downsample, exprsco_to_blndsco,
    exprsco_to_rawsco, exprsco_to_seprsco, ndf_to_rawsco, rawsco_to_exprsco,
    rawsco_to_ndf, seprsco_to_exprsco)
from nesmdb.vgm import ndf_to_ndr, ndr_to_vgm, vgm_to_ndr

EXPECTED_NOTES = [n for _, _, n in synth.SCORE_NOTES]


class TestRawsco:
  def test_tuple_shape_and_dtypes(self, score_rawsco):
    clock, rate, nsamps, score = score_rawsco
    assert clock == float(synth.NTSC_CLOCK)
    assert rate == 44100
    assert nsamps == 4 * 5512
    assert score.shape == (nsamps, 4, 4)
    assert score.dtype == np.uint8

  def test_one_row_per_sample(self, score_rawsco):
    _, _, nsamps, score = score_rawsco
    assert score.shape[0] == nsamps

  def test_pulse1_timer_tracks_the_written_registers(self, score_rawsco):
    _, _, _, score = score_rawsco
    timers = (score[:, 0, 0].astype(np.uint16) << 8) + score[:, 0, 1]
    expected = [tl + (th << 8) for tl, th, _ in synth.SCORE_NOTES]
    assert sorted(set(timers.tolist())) == sorted(expected)

  def test_silent_channels_stay_zero(self, score_rawsco):
    _, _, _, score = score_rawsco
    # p2 / tr / noise are enabled but never given a timer or volume.
    assert not score[:, 1, :3].any()
    assert not score[:, 2, :2].any()
    assert not score[:, 3, 1:3].any()

  def test_duty_is_recorded_as_the_pulse_timbre_field(self, score_rawsco):
    _, _, _, score = score_rawsco
    assert set(score[:, 0, 3].tolist()) == {2}

  def test_pal_clock_is_carried_through(self):
    vgm = synth.build_vgm(synth.score_melody_commands(samples_per_note=441),
                          clock=synth.PAL_CLOCK)
    from nesmdb.vgm import ndr_to_ndf
    clock, _, _, _ = ndf_to_rawsco(ndr_to_ndf(vgm_to_ndr(vgm)))
    assert clock == float(synth.PAL_CLOCK)


class TestExprsco:
  def test_tuple_shape_and_dtypes(self, score_exprsco):
    rate, nsamps, score = score_exprsco
    assert rate == 44100
    assert nsamps == 4 * 5512
    assert score.shape == (nsamps, 4, 3)
    assert score.dtype == np.uint8

  def test_pitches_match_the_fixture(self, score_exprsco):
    _, _, score = score_exprsco
    assert sorted(set(score[:, 0, 0].tolist())) == sorted(EXPECTED_NOTES)

  def test_note_order_matches_the_fixture(self, score_exprsco):
    _, _, score = score_exprsco
    seen = []
    for n in score[:, 0, 0].tolist():
      if not seen or seen[-1] != n:
        seen.append(n)
    assert seen == EXPECTED_NOTES

  def test_velocity_follows_the_pulse_volume(self, score_exprsco):
    _, _, score = score_exprsco
    assert set(score[:, 0, 1].tolist()) == {15}

  def test_timbre_follows_the_pulse_duty(self, score_exprsco):
    _, _, score = score_exprsco
    assert set(score[:, 0, 2].tolist()) == {2}

  def test_noise_channel_stores_period_not_pitch(self):
    vgm = synth.build_vgm([
        synth.apu(0x17, 0x40), synth.apu(0x15, 0x08),
        synth.apu(0x0c, 0x3f),           # noise: halt, constant volume 15
        synth.apu(0x0e, 0x05),           # period index 5
        synth.apu(0x0f, 0x08),           # length counter load
        synth.wait(441),
    ])
    from nesmdb.vgm import ndr_to_ndf
    _, _, score = rawsco_to_exprsco(ndf_to_rawsco(ndr_to_ndf(vgm_to_ndr(vgm))))
    # rawsco stores 16 - period; exprsco copies it into the note slot.
    assert set(score[:, 3, 0].tolist()) == {16 - 5}

  @pytest.mark.parametrize('lo,hi', [(21, 108), (40, 80)])
  def test_midi_valid_range_clips_to_zero(self, score_rawsco, lo, hi):
    _, _, score = rawsco_to_exprsco(score_rawsco, midi_valid_range=(lo, hi))
    present = {n for n in score[:, :3, 0].ravel().tolist() if n}
    assert all(lo <= n <= hi for n in present)
    assert present == {n for n in EXPECTED_NOTES if lo <= n <= hi}

  def test_velocity_is_zero_where_no_note_sounds(self, score_rawsco):
    _, _, score = rawsco_to_exprsco(score_rawsco, midi_valid_range=(70, 108))
    # Every fixture note is now out of range, so nothing sounds.
    assert not score[:, :3, 0].any()
    assert not score[:, :3, 1].any()


class TestDownsample:
  def test_frame_count_and_contents(self, score_exprsco):
    rate, nsamps, score = exprsco_downsample(score_exprsco, 24., False)
    assert rate == 24.
    assert nsamps == 4 * 5512
    assert score.shape == (11, 4, 3)
    assert score[:, 0, 0].tolist() == [69, 69, 69, 60, 60, 60, 53, 53, 53, 64, 64]

  def test_velocity_and_timbre_survive_downsampling(self, score_exprsco):
    """Regression: SciPy >= 1.11 defaults to keepdims=False.

    With the modern default, ``mode(frame)[0][0]`` is a *scalar* -- the mode
    of the note column -- which then broadcasts over (note, velocity,
    timbre), overwriting velocity and timbre with the note number.
    """
    _, _, score = exprsco_downsample(score_exprsco, 24., False)
    assert score[:, 0, 1].tolist() == [15] * 11
    assert score[:, 0, 2].tolist() == [2] * 11
    # and specifically not the note number
    assert not np.array_equal(score[:, 0, 1], score[:, 0, 0])

  def test_silent_channels_report_their_timbre_not_a_note(self, score_exprsco):
    _, _, score = exprsco_downsample(score_exprsco, 24., False)
    assert not score[:, 1, 0].any()
    assert not score[:, 1, 1].any()

  def test_44100_is_a_no_op(self, score_exprsco):
    out = exprsco_downsample(score_exprsco, 44100., False)
    assert out[0] == score_exprsco[0]
    assert np.array_equal(out[2], score_exprsco[2])

  @pytest.mark.parametrize('rate', [6., 12., 24., 48.])
  def test_frame_count_follows_the_rate(self, score_exprsco, rate):
    _, nsamps, score = exprsco_downsample(score_exprsco, rate, False)
    assert score.shape[0] == int((nsamps / 44100.) * rate)

  def test_dtype_is_preserved(self, score_exprsco):
    assert exprsco_downsample(score_exprsco, 24., False)[2].dtype == np.uint8

  def test_adaptive_rate_no_longer_raises_type_error(self):
    """Regression: rate=None used to hit `abs(None - 44100.)`.

    Too few onsets to estimate a tempo must raise the documented
    "Too few intervals" error, not TypeError.
    """
    with pytest.raises(Exception) as excinfo:
      exprsco_downsample((44100., 100, np.zeros((100, 4, 3), np.uint8)),
                         None, False)
    assert 'Too few intervals' in str(excinfo.value)
    assert not isinstance(excinfo.value, TypeError)

  def test_adaptive_rate_estimates_a_tempo(self):
    # 40 onsets spaced 4410 samples apart => 10 notes per second.
    score = np.zeros((44100, 4, 3), np.uint8)
    for i in range(10):
      for ch in range(4):
        lo = i * 4410
        score[lo:lo + 2205, ch, 0] = 60 + i
        score[lo:lo + 2205, ch, 1] = 15
    rate, _, out = exprsco_downsample((44100., 44100, score), None, False)
    assert 9.9 < rate < 10.1
    assert out.shape[0] == int(rate)


class TestSeprsco:
  def test_shape_and_dtype(self, score_exprsco):
    down = exprsco_downsample(score_exprsco, 24., False)
    rate, nsamps, score = exprsco_to_seprsco(down)
    assert rate == 24.
    assert nsamps == down[1]
    assert score.shape == (11, 4)
    assert score.dtype == np.uint8

  def test_keeps_notes_drops_velocity_and_timbre(self, score_exprsco):
    down = exprsco_downsample(score_exprsco, 24., False)
    _, _, sep = exprsco_to_seprsco(down)
    assert np.array_equal(sep, down[2][:, :, 0])

  def test_round_trip_restores_fixed_velocities(self, score_exprsco):
    down = exprsco_downsample(score_exprsco, 24., False)
    back = seprsco_to_exprsco(exprsco_to_seprsco(down))
    assert np.array_equal(back[2][:, :, 0], down[2][:, :, 0])
    # Velocity 15 everywhere except triangle, which has no volume control.
    assert set(back[2][:, 0, 1].tolist()) == {15}
    assert set(back[2][:, 2, 1].tolist()) == {0}
    # Timbre is not recoverable.
    assert not back[2][:, :, 2].any()


class TestBlndsco:
  def test_frames_are_sorted_active_notes(self, score_exprsco):
    down = exprsco_downsample(score_exprsco, 24., False)
    rate, nsamps, frames = exprsco_to_blndsco(down)
    assert rate == 24.
    assert nsamps == down[1]
    assert len(frames) == 11
    for frame, note in zip(frames, [69, 69, 69, 60, 60, 60, 53, 53, 53, 64, 64]):
      assert list(frame) == [note]
      assert frame == sorted(frame)

  def test_blends_simultaneous_pulse_notes(self):
    score = np.zeros((2, 4, 3), np.uint8)
    score[:, 0, 0] = 72
    score[:, 1, 0] = 60
    score[:, 2, 0] = 64
    score[:, 3, 0] = 11       # noise -- must be excluded
    _, _, frames = exprsco_to_blndsco((24., 2, score))
    assert [list(f) for f in frames] == [[60, 64, 72], [60, 64, 72]]

  def test_round_trip_shape_and_velocities(self):
    score = np.zeros((3, 4, 3), np.uint8)
    score[:, 0, 0] = 72
    score[:, 1, 0] = 60
    _, _, frames = exprsco_to_blndsco((24., 3, score))
    rate, nsamps, back = blndsco_to_exprsco((24., 3, frames))
    assert back.shape == (3, 4, 3)
    assert back.dtype == np.uint8
    # Voices are reassigned in sorted order, so 60 lands on p1 and 72 on p2.
    assert back[:, 0, 0].tolist() == [60, 60, 60]
    assert back[:, 1, 0].tolist() == [72, 72, 72]
    assert back[:, 0, 1].tolist() == [15, 15, 15]
    assert back[:, 2, 1].tolist() == [0, 0, 0]

  def test_empty_frames_are_allowed(self):
    _, _, back = blndsco_to_exprsco((24., 2, [[], []]))
    assert back.shape == (2, 4, 3)
    assert not back[:, :, 0].any()


class TestExprscoToRawsco:
  def test_shape_and_dtype(self, score_exprsco):
    clock, rate, nsamps, score = exprsco_to_rawsco(score_exprsco)
    assert clock == 1789773.
    assert rate == 44100
    assert score.shape == (score_exprsco[2].shape[0], 4, 4)
    assert score.dtype == np.uint8

  def test_pitch_round_trips_through_the_timer(self, score_exprsco):
    down = exprsco_downsample(score_exprsco, 24., False)
    raw = exprsco_to_rawsco(down)[3]
    # NOTE: the rawsco/exprsco `nsamps` field always counts 44.1 kHz samples,
    # independently of how many score frames the array holds, so it has to be
    # restated as the frame count before feeding a downsampled score back in.
    again = rawsco_to_exprsco((1789773., 44100, raw.shape[0], raw))
    assert again[2][:, 0, 0].tolist() == down[2][:, 0, 0].tolist()

  def test_timer_is_split_across_high_and_low_bytes(self):
    # MIDI 33 (A1, 55 Hz) needs an 11-bit pulse timer: 2033 = 0x7f1.
    score = np.zeros((1, 4, 3), np.uint8)
    score[0, 0, 0] = 33
    score[0, 0, 1] = 15
    _, _, _, raw = exprsco_to_rawsco((44100., 1, score))
    th, tl = int(raw[0, 0, 0]), int(raw[0, 0, 1])
    assert (th, tl) == (0x07, 0xf1)
    assert (th << 8) + tl == 2033

  def test_timer_is_masked_to_eleven_bits(self):
    """Pulse timers are 11 bits, so notes below ~A1 cannot be represented."""
    score = np.zeros((1, 4, 3), np.uint8)
    score[0, 0, 0] = 21       # 27.5 Hz -> timer 4067, out of range
    score[0, 0, 1] = 15
    _, _, _, raw = exprsco_to_rawsco((44100., 1, score))
    th, tl = int(raw[0, 0, 0]), int(raw[0, 0, 1])
    assert (th << 8) + tl == 4067 & 0b11111111111

  def test_silent_notes_produce_a_zero_timer(self):
    score = np.zeros((2, 4, 3), np.uint8)
    _, _, _, raw = exprsco_to_rawsco((44100., 2, score))
    assert not raw[:, :3, :2].any()


class TestNumpyPromotionRegression:
  """`(th << 8) + tl` on numpy.uint8 scalars.

  NumPy 1.x promoted this to int64 via value-based casting; NumPy 2 (NEP 50)
  keeps it in uint8, so an 11-bit timer silently truncated to its low byte.
  Channel on/off detection in rawsco_to_ndf then missed every timer that is
  an exact multiple of 256.
  """

  @pytest.mark.parametrize('th', [1, 2, 7])
  def test_timer_high_byte_alone_enables_the_channel(self, th):
    score = np.zeros((1, 4, 4), np.uint8)
    score[0, 0, 0] = th     # timer high
    score[0, 0, 1] = 0      # timer low == 0 -> truncation hides the note
    score[0, 0, 2] = 15     # volume
    ndf = rawsco_to_ndf((1789773., 44100, 1, score))
    enables = [c for c in ndf
               if c[0] == 'apu' and c[1] == 'ch' and c[2] == 'p1' and c[3] == 1]
    assert enables, 'pulse 1 was never enabled; timer truncated to 0'
    assert ('apu', 'p1', 'th', th, 0, 3) in ndf

  def test_ndf_payloads_are_plain_ints(self, score_rawsco):
    down = exprsco_downsample(rawsco_to_exprsco(score_rawsco), 24., False)
    ndf = rawsco_to_ndf(exprsco_to_rawsco(down))
    for comm in ndf:
      if comm[0] == 'apu':
        assert type(comm[3]) is int, type(comm[3])
        assert type(comm[4]) is int
        assert type(comm[5]) is int

  def test_no_numpy_overflow_warnings(self, score_rawsco):
    import warnings
    down = exprsco_downsample(rawsco_to_exprsco(score_rawsco), 24., False)
    with warnings.catch_warnings():
      warnings.simplefilter('error', RuntimeWarning)
      rawsco_to_ndf(exprsco_to_rawsco(down))


class TestRawscoToNdf:
  def test_wait_total_matches_the_sample_count(self, score_exprsco):
    down = exprsco_downsample(score_exprsco, 24., False)
    rawsco = exprsco_to_rawsco(down)
    ndf = rawsco_to_ndf(rawsco)
    assert sum(c[1] for c in ndf if c[0] == 'wait') == down[1]

  def test_audio_rate_scores_emit_one_sample_waits(self, score_rawsco):
    ndf = rawsco_to_ndf(exprsco_to_rawsco(rawsco_to_exprsco(score_rawsco)))
    waits = [c[1] for c in ndf if c[0] == 'wait']
    assert set(waits) == {1}
    assert sum(waits) == score_rawsco[2]

  def test_result_serializes_to_a_valid_vgm(self, score_exprsco):
    down = exprsco_downsample(score_exprsco, 24., False)
    ndf = rawsco_to_ndf(exprsco_to_rawsco(down))
    vgm = ndr_to_vgm(ndf_to_ndr(ndf))
    ndr = vgm_to_ndr(vgm)
    assert sum(c[1] for c in ndr if c[0] == 'wait') == down[1]
