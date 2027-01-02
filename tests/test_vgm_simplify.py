"""VGM simplification, channel isolation and shortening."""

import struct

import pytest

import synth
from nesmdb.vgm import ndr_to_vgm, vgm_shorten, vgm_simplify, vgm_to_ndr

# Register addresses by channel, as filtered by vgm_simplify.
P1 = ['00', '01', '02', '03']
P2 = ['04', '05', '06', '07']
TR = ['08', '09', '0a', '0b']
NO = ['0c', '0d', '0e', '0f']
DM = ['10', '11', '12', '13']
ALWAYS = ['15', '17']


def registers_written(vgm):
  return [c[1] for c in vgm_to_ndr(vgm) if c[0] == 'apu']


class TestHeaderNormalization:
  def test_loop_rate_and_volume_fields_are_cleared(self):
    vgm = synth.build_vgm(
        [synth.apu(0x15, 0x0f), synth.wait(100)],
        loop_offset=0x20, loop_nsamps=50, volume=0x10,
        loop_base=0x02, loop_modifier=0x03)
    out, _ = vgm_simplify(vgm)
    assert struct.unpack('<I', out[0x1c:0x20])[0] == 0
    assert struct.unpack('<I', out[0x20:0x24])[0] == 0
    assert struct.unpack('<I', out[0x24:0x28])[0] == 0
    assert out[0x7c:0x80] == b'\x00\x00\x00\x00'

  @pytest.mark.parametrize('flag', [0x80000000, 0x40000000, 0xc0000000])
  def test_clock_flag_bits_are_stripped(self, flag):
    vgm = synth.build_vgm([synth.wait(100)], clock=synth.NTSC_CLOCK | flag)
    out, _ = vgm_simplify(vgm)
    assert struct.unpack('<I', out[0x84:0x88])[0] == synth.NTSC_CLOCK
    # ...which is precisely what makes the result parseable again
    assert vgm_to_ndr(out)[0] == ('clock', synth.NTSC_CLOCK)

  @pytest.mark.parametrize('clock', [synth.NTSC_CLOCK, synth.PAL_CLOCK])
  def test_clock_rate_is_otherwise_preserved(self, clock):
    vgm = synth.build_vgm([synth.wait(100)], clock=clock)
    out, _ = vgm_simplify(vgm)
    assert struct.unpack('<I', out[0x84:0x88])[0] == clock

  def test_total_sample_count_is_untouched(self, all_channel_vgm):
    out, _ = vgm_simplify(all_channel_vgm)
    assert out[0x18:0x1c] == all_channel_vgm[0x18:0x1c]
    assert struct.unpack('<I', out[0x18:0x1c])[0] == 4410 + 441

  def test_returns_bytes(self, melody_vgm):
    out, delcmds = vgm_simplify(melody_vgm)
    assert isinstance(out, bytes)
    assert isinstance(delcmds, int)


class TestFiltering:
  def test_dmc_and_expansion_writes_are_removed(self, all_channel_vgm):
    out, delcmds = vgm_simplify(all_channel_vgm)

    # 4 DMC writes are counted; the 0x54 / 0xa0 expansion writes are deleted
    # but, as upstream, not counted.
    assert delcmds == 4
    # 4 DMC + 1 YM2612 + 1 AY8910 commands, 3 bytes each.
    assert len(out) == len(all_channel_vgm) - 6 * 3

    regs = registers_written(out)
    assert not set(regs) & set(DM)
    assert set(regs) == set(ALWAYS) | set(P1) | set(P2) | {'08', '0a', '0b'} \
        | {'0c', '0e', '0f'}

  def test_eof_offset_is_corrected(self, all_channel_vgm):
    out, _ = vgm_simplify(all_channel_vgm)
    assert struct.unpack('<I', out[0x04:0x08])[0] == len(out) - 0x04
    # and the result is therefore accepted by the parser
    vgm_to_ndr(out)

  def test_data_blocks_are_removed_and_counted(self):
    vgm = synth.build_vgm([
        synth.apu(0x15, 0x0f),
        synth.data_block(bytes(64)),
        synth.wait(100),
    ])
    out, delcmds = vgm_simplify(vgm)
    assert delcmds == 1
    assert len(out) == len(vgm) - (3 + 4 + 64)
    assert not [c for c in vgm_to_ndr(out) if c[0] == 'ram']

  def test_nodm_false_keeps_dmc(self, all_channel_vgm):
    out, delcmds = vgm_simplify(all_channel_vgm, nodm=False)
    assert delcmds == 0
    assert set(registers_written(out)) >= set(DM)

  @pytest.mark.parametrize('kwarg,removed,kept', [
      ('nop1', P1, P2 + ALWAYS),
      ('nop2', P2, P1 + ALWAYS),
      ('notr', TR, P1 + P2 + ALWAYS),
      ('nono', NO, P1 + P2 + ALWAYS),
  ])
  def test_channel_isolation(self, all_channel_vgm, kwarg, removed, kept):
    out, _ = vgm_simplify(all_channel_vgm, **{kwarg: True})
    regs = set(registers_written(out))
    assert not regs & set(removed)
    assert regs >= set(kept) & _present(all_channel_vgm)

  def test_isolating_everything_leaves_only_status_registers(
      self, all_channel_vgm):
    out, _ = vgm_simplify(all_channel_vgm, nop1=True, nop2=True, notr=True,
                          nono=True)
    assert set(registers_written(out)) == set(ALWAYS)

  def test_filtering_does_not_change_wait_durations(self, all_channel_vgm):
    before = [c for c in vgm_to_ndr(vgm_simplify(all_channel_vgm)[0])
              if c[0] == 'wait']
    after = [c for c in vgm_to_ndr(
        vgm_simplify(all_channel_vgm, nop1=True, nono=True)[0])
        if c[0] == 'wait']
    assert before == after == [('wait', 4410), ('wait', 441)]


def _present(vgm):
  """Registers actually written by an un-simplified fixture."""
  out, _ = vgm_simplify(vgm, nodm=False)
  return set(registers_written(out))


class TestIdempotence:
  def test_simplify_twice_is_a_no_op(self, all_channel_vgm):
    once, first = vgm_simplify(all_channel_vgm)
    twice, second = vgm_simplify(once)
    assert second == 0
    assert twice == once

  def test_input_is_not_mutated(self, all_channel_vgm):
    original = bytes(all_channel_vgm)
    vgm_simplify(all_channel_vgm)
    assert all_channel_vgm == original


class TestShorten:
  def test_keeps_at_most_nmax_commands(self, melody_vgm):
    full = vgm_to_ndr(melody_vgm)
    short = vgm_to_ndr(vgm_shorten(melody_vgm, 5))
    assert short[0] == full[0]
    assert len(short) - 1 <= 5
    assert short[1:] == full[1:6]

  def test_start_offset_skips_leading_commands(self, melody_vgm):
    full = vgm_to_ndr(melody_vgm)
    short = vgm_to_ndr(vgm_shorten(melody_vgm, 4, start=2))
    assert short[1:] == full[3:7]

  def test_sample_count_matches_retained_waits(self, melody_vgm):
    short = vgm_shorten(melody_vgm, 8)
    ndr = vgm_to_ndr(short)
    assert struct.unpack('<I', short[0x18:0x1c])[0] == \
        sum(c[1] for c in ndr if c[0] == 'wait')

  def test_nmax_larger_than_stream_is_lossless(self, melody_vgm):
    full = vgm_to_ndr(melody_vgm)
    assert vgm_to_ndr(vgm_shorten(melody_vgm, 10_000)) == full

  def test_shorten_preserves_clock(self):
    vgm = synth.build_vgm([synth.apu(0x15, 0x0f), synth.wait(10)],
                          clock=synth.PAL_CLOCK)
    assert vgm_to_ndr(vgm_shorten(vgm, 1))[0] == ('clock', synth.PAL_CLOCK)


class TestMalformedInput:
  def test_truncated_header(self):
    with pytest.raises(ValueError, match='too short'):
      vgm_simplify(b'Vgm ' + b'\x00' * 32)

  def test_missing_halt_command(self):
    vgm = synth.build_vgm([synth.apu(0x15, 0x0f)], terminate=False,
                          total_nsamps=0)
    with pytest.raises(ValueError, match='ran off the end'):
      vgm_simplify(vgm)

  def test_unknown_command(self):
    vgm = synth.build_vgm([synth.wait(1), b'\x4f'], terminate=False,
                          total_nsamps=1)
    with pytest.raises(NotImplementedError, match='Unknown VGM command 4f'):
      vgm_simplify(vgm)

  def test_truncated_apu_write(self):
    vgm = synth.build_vgm([b'\xb4\x15'], terminate=False, total_nsamps=0)
    with pytest.raises(ValueError, match='incomplete'):
      vgm_simplify(vgm)

  def test_truncated_data_block_header(self):
    vgm = synth.build_vgm([b'\x67\x66\xc2\x00'], terminate=False,
                          total_nsamps=0)
    with pytest.raises(ValueError, match='incomplete'):
      vgm_simplify(vgm)


def test_simplified_output_is_accepted_by_the_round_trip(all_channel_vgm):
  simple, _ = vgm_simplify(all_channel_vgm)
  ndr = vgm_to_ndr(simple)
  assert vgm_to_ndr(ndr_to_vgm(ndr)) == ndr
