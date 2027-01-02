"""NES-MDB MIDI import/export: timing, metadata and the round trip."""

import os
import tempfile

import numpy as np
import pytest

import synth
from nesmdb.score import (
    exprsco_downsample, exprsco_to_midi, midi_to_exprsco, ndf_to_rawsco,
    rawsco_to_exprsco)
from nesmdb.vgm import ndr_to_ndf, vgm_to_ndr

pretty_midi = pytest.importorskip('pretty_midi')


def parse(midi_bytes):
  with tempfile.TemporaryDirectory() as d:
    fp = os.path.join(d, 'score.mid')
    with open(fp, 'wb') as f:
      f.write(midi_bytes)
    return pretty_midi.PrettyMIDI(fp)


@pytest.fixture(scope='module')
def midi_bytes(request):
  vgm = synth.build_vgm(synth.score_melody_commands())
  exprsco = rawsco_to_exprsco(ndf_to_rawsco(ndr_to_ndf(vgm_to_ndr(vgm))))
  return exprsco_to_midi(exprsco), exprsco


class TestExport:
  def test_returns_a_standard_midi_file(self, midi_bytes):
    midi, _ = midi_bytes
    assert isinstance(midi, bytes)
    assert midi[:4] == b'MThd'

  def test_resolution_and_tempo_metadata(self, midi_bytes):
    midi, _ = midi_bytes
    pm = parse(midi)
    assert pm.resolution == 22050
    _, tempi = pm.get_tempo_changes()
    assert pytest.approx(120.0, abs=0.5) == float(tempi[0])

  def test_end_of_song_sentinel(self, midi_bytes):
    midi, exprsco = midi_bytes
    pm = parse(midi)
    assert len(pm.time_signature_changes) == 2
    first, last = pm.time_signature_changes
    assert (first.numerator, first.denominator) == (4, 4)
    assert (last.numerator, last.denominator) == (1, 1)
    assert pytest.approx(exprsco[1] / 44100., rel=1e-4) == last.time

  def test_instrument_names_and_programs(self):
    # Give every voice a note so that none are dropped on write.
    score = np.zeros((4410, 4, 3), np.uint8)
    for ch, note in enumerate([72, 67, 60, 9]):
      score[:, ch, 0] = note
      score[:, ch, 1] = 15
    pm = parse(exprsco_to_midi((44100., 4410, score)))
    by_name = {i.name: i for i in pm.instruments}
    assert set(by_name) == {'p1', 'p2', 'tr', 'no'}
    assert by_name['p1'].program == \
        pretty_midi.instrument_name_to_program('Lead 1 (square)')
    assert by_name['p2'].program == \
        pretty_midi.instrument_name_to_program('Lead 2 (sawtooth)')
    assert by_name['tr'].program == \
        pretty_midi.instrument_name_to_program('Synth Bass 1')
    assert by_name['no'].is_drum
    assert not by_name['p1'].is_drum

  def test_note_boundaries_match_sample_positions(self, midi_bytes):
    midi, _ = midi_bytes
    pm = parse(midi)
    p1 = next(i for i in pm.instruments if i.name == 'p1')
    starts = sorted(round(n.start * 44100) for n in p1.notes)
    assert starts == [0, 5512, 11024, 16536]
    assert sorted(n.pitch for n in p1.notes) == \
        sorted(n for _, _, n in synth.SCORE_NOTES)

  def test_triangle_velocity_is_forced_to_one(self):
    score = np.zeros((441, 4, 3), np.uint8)
    score[:, 2, 0] = 60
    score[:, 2, 1] = 0
    pm = parse(exprsco_to_midi((44100., 441, score)))
    tr = next(i for i in pm.instruments if i.name == 'tr')
    # MIDI has no velocity-0 note-on, so triangle notes are written at 1.
    assert [n.velocity for n in tr.notes] == [1]

  def test_input_array_is_not_mutated(self):
    score = np.zeros((441, 4, 3), np.uint8)
    score[:, 2, 0] = 60
    score[:, 2, 1] = 9          # a triangle velocity the exporter overwrites
    before = score.copy()
    exprsco_to_midi((44100., 441, score))
    assert np.array_equal(score, before)

  def test_velocity_changes_become_cc11(self):
    score = np.zeros((900, 4, 3), np.uint8)
    score[:, 0, 0] = 60
    score[:450, 0, 1] = 15
    score[450:, 0, 1] = 7
    pm = parse(exprsco_to_midi((44100., 900, score)))
    p1 = next(i for i in pm.instruments if i.name == 'p1')
    cc11 = [c for c in p1.control_changes if c.number == 11]
    assert [c.value for c in cc11] == [7]
    assert round(cc11[0].time * 44100) == 450

  def test_timbre_changes_become_cc12(self):
    score = np.zeros((900, 4, 3), np.uint8)
    score[:, 0, 0] = 60
    score[:, 0, 1] = 15
    score[450:, 0, 2] = 3
    pm = parse(exprsco_to_midi((44100., 900, score)))
    p1 = next(i for i in pm.instruments if i.name == 'p1')
    cc12 = [c for c in p1.control_changes if c.number == 12]
    assert [c.value for c in cc12] == [3]
    assert round(cc12[0].time * 44100) == 450


class TestRoundTrip:
  def test_exprsco_survives_a_midi_round_trip(self, midi_bytes):
    midi, exprsco = midi_bytes
    rate, nsamps, score = midi_to_exprsco(midi)
    assert rate == 44100
    assert nsamps == exprsco[1]
    assert score.shape == exprsco[2].shape
    assert score.dtype == np.uint8
    assert np.array_equal(score, exprsco[2])

  def test_all_four_voices_survive(self):
    score = np.zeros((4410, 4, 3), np.uint8)
    for ch, note in enumerate([72, 67, 60, 9]):
      score[:, ch, 0] = note
      score[:, ch, 1] = 15
    score[:, 2, 1] = 0          # triangle has no volume
    score[:, 0, 2] = 2          # a duty value to carry on CC 12
    back = midi_to_exprsco(exprsco_to_midi((44100., 4410, score)))[2]
    assert np.array_equal(back, score)

  def test_downsampled_scores_round_trip(self, midi_bytes):
    _, exprsco = midi_bytes
    down = exprsco_downsample(exprsco, 24., False)
    # MIDI always carries 44.1 kHz timing, so re-import then re-downsample.
    back = midi_to_exprsco(exprsco_to_midi(exprsco))
    assert np.array_equal(
        exprsco_downsample(back, 24., False)[2], down[2])

  def test_empty_score_round_trips(self):
    score = np.zeros((441, 4, 3), np.uint8)
    back = midi_to_exprsco(exprsco_to_midi((44100., 441, score)))
    assert back[1] == 441
    assert not back[2].any()

  def test_adjacent_notes_are_separated(self):
    score = np.zeros((900, 4, 3), np.uint8)
    score[:450, 0, 0] = 60
    score[450:, 0, 0] = 62
    score[:, 0, 1] = 15
    pm = parse(exprsco_to_midi((44100., 900, score)))
    p1 = next(i for i in pm.instruments if i.name == 'p1')
    assert len(p1.notes) == 2
    assert round(p1.notes[0].end * 44100) == 450
    assert round(p1.notes[1].start * 44100) == 450
    assert np.array_equal(
        midi_to_exprsco(exprsco_to_midi((44100., 900, score)))[2], score)


class TestMalformedInput:
  def test_garbage_is_rejected(self):
    with pytest.raises(Exception):
      midi_to_exprsco(b'not a midi file at all')

  def test_missing_end_of_song_sentinel_is_rejected(self):
    pm = pretty_midi.PrettyMIDI(initial_tempo=120, resolution=22050)
    ins = pretty_midi.Instrument(
        program=pretty_midi.instrument_name_to_program('Lead 1 (square)'),
        name='p1')
    ins.notes.append(pretty_midi.Note(velocity=15, pitch=60, start=0., end=1.))
    pm.instruments.append(ins)
    with tempfile.TemporaryDirectory() as d:
      fp = os.path.join(d, 'x.mid')
      pm.write(fp)
      with open(fp, 'rb') as f:
        data = f.read()
    with pytest.raises(AssertionError):
      midi_to_exprsco(data)

  def test_unknown_instrument_name_is_rejected(self):
    pm = pretty_midi.PrettyMIDI(initial_tempo=120, resolution=22050)
    ins = pretty_midi.Instrument(program=0, name='bogus')
    ins.notes.append(pretty_midi.Note(velocity=15, pitch=60, start=0., end=1.))
    pm.instruments.append(ins)
    pm.time_signature_changes.append(pretty_midi.TimeSignature(1, 1, 1.))
    with tempfile.TemporaryDirectory() as d:
      fp = os.path.join(d, 'x.mid')
      pm.write(fp)
      with open(fp, 'rb') as f:
        data = f.read()
    with pytest.raises(ValueError):
      midi_to_exprsco(data)
