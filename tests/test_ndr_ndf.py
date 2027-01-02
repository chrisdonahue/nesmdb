"""NDR <-> NDF: channel mapping, register bitmasks, atom ordering."""

import pytest

import synth
from nesmdb import apu
from nesmdb.vgm import ndf_to_ndr, ndr_to_ndf, vgm_to_ndr

# Register address -> channel, exactly as the APU memory map defines it.
REG_TO_CHANNEL = {}
for _reg in range(0x00, 0x04):
  REG_TO_CHANNEL[_reg] = 'p1'
for _reg in range(0x04, 0x08):
  REG_TO_CHANNEL[_reg] = 'p2'
for _reg in range(0x08, 0x0c):
  REG_TO_CHANNEL[_reg] = 'tr'
for _reg in range(0x0c, 0x10):
  REG_TO_CHANNEL[_reg] = 'no'
for _reg in range(0x10, 0x14):
  REG_TO_CHANNEL[_reg] = 'dm'
REG_TO_CHANNEL[0x15] = 'ch'
REG_TO_CHANNEL[0x17] = 'fc'


def expand(reg, val):
  """Run one APU write through ndr_to_ndf and return the 'apu' tuples."""
  ndr = [('clock', synth.NTSC_CLOCK),
         ('apu', '{:02x}'.format(reg), '{:02x}'.format(val))]
  return [c for c in ndr_to_ndf(ndr) if c[0] == 'apu']


class TestChannelMapping:
  # tr[1] (0x09) and no[1] (0x0d) are unused on the NES APU and expand to
  # nothing, so they cannot report a channel.
  UNUSED_REGS = {0x09, 0x0d}

  @pytest.mark.parametrize('reg,channel', sorted(REG_TO_CHANNEL.items()))
  def test_register_maps_to_expected_channel(self, reg, channel):
    out = expand(reg, 0x00)
    if reg in self.UNUSED_REGS:
      assert out == []
      return
    assert out, 'register 0x{:02x} produced no NDF commands'.format(reg)
    assert {c[1] for c in out} == {channel}

  @pytest.mark.parametrize('reg,channel', sorted(REG_TO_CHANNEL.items()))
  def test_register_offset_is_relative_to_its_channel(self, reg, channel):
    expected = reg - apu.register_memory_offsets[channel]
    for comm in expand(reg, 0x00):
      assert comm[5] == expected

  @pytest.mark.parametrize('reg', [0x14, 0x16, 0x18, 0x7f])
  def test_unmapped_registers_are_rejected(self, reg):
    with pytest.raises(NotImplementedError, match='Unknown register'):
      expand(reg, 0x00)

  def test_registers_with_no_functions_expand_to_nothing(self):
    # tr[1] and no[1] are unused on the NES APU.
    assert expand(0x09, 0xff) == []
    assert expand(0x0d, 0xff) == []


class TestBitmaskDecoding:
  @pytest.mark.parametrize('reg,val,expected', [
      # p1[0] = DDLCVVVV
      (0x00, 0b10111111, [('du', 2), ('lh', 1), ('cv', 1), ('vo', 15)]),
      (0x00, 0b00000000, [('du', 0), ('lh', 0), ('cv', 0), ('vo', 0)]),
      (0x00, 0b11111111, [('du', 3), ('lh', 1), ('cv', 1), ('vo', 15)]),
      # p1[1] = EPPPNSSS
      (0x01, 0b10111001, [('se', 1), ('sp', 3), ('sn', 1), ('ss', 1)]),
      # p1[2] = TTTTTTTT (timer low)
      (0x02, 0xfd, [('tl', 0xfd)]),
      # p1[3] = LLLLLTTT (length load, timer high)
      (0x03, 0b00001010, [('ll', 1), ('th', 2)]),
      # tr[0] = CRRRRRRR
      (0x08, 0b11111111, [('lh', 1), ('lr', 127)]),
      # no[0] = --LCVVVV
      (0x0c, 0b00111111, [('lh', 1), ('cv', 1), ('vo', 15)]),
      # no[2] = L---PPPP
      (0x0e, 0b10000101, [('nl', 1), ('np', 5)]),
      # no[3] = LLLLL---
      (0x0f, 0b00001000, [('ll', 1)]),
      # dm[0] = IL--RRRR
      (0x10, 0b11001111, [('iq', 1), ('lo', 1), ('fr', 15)]),
      # ch = ---DNT21
      (0x15, 0b00011111, [('dm', 1), ('no', 1), ('tr', 1), ('p2', 1), ('p1', 1)]),
      (0x15, 0b00000101, [('dm', 0), ('no', 0), ('tr', 1), ('p2', 0), ('p1', 1)]),
      # fc = MI------
      (0x17, 0b11000000, [('mo', 1), ('iq', 1)]),
      (0x17, 0b01000000, [('mo', 0), ('iq', 1)]),
  ])
  def test_field_extraction(self, reg, val, expected):
    out = expand(reg, val)
    assert [(c[2], c[3]) for c in out] == expected

  @pytest.mark.parametrize('ch,func', [
      (ch, func)
      for ch, offsets in apu.register_function_bitmasks.items()
      for funcs in offsets.values()
      for func, _ in funcs
  ])
  def test_every_field_fits_its_bitmask(self, ch, func):
    """Decoded values must always be < 2**popcount(mask)."""
    mask = apu.func_to_bitmask(ch, func)
    nbits = bin(mask).count('1')
    offset = apu.func_to_offset(ch, func)
    reg = apu.register_memory_offsets[ch] + offset
    for val in range(256):
      for comm in expand(reg, val):
        if comm[2] == func:
          assert 0 <= comm[3] < 2 ** nbits

  def test_func_to_max_matches_bitmask_width(self):
    assert apu.func_to_max('p1', 'du') == 4
    assert apu.func_to_max('p1', 'vo') == 16
    assert apu.func_to_max('p1', 'tl') == 256
    assert apu.func_to_max('tr', 'lr') == 128
    assert apu.func_to_max('ch', 'p1') == 2

  def test_unknown_function_is_rejected(self):
    with pytest.raises(ValueError):
      apu.func_to_bitmask('p1', 'zz')
    with pytest.raises(ValueError):
      apu.func_to_offset('p1', 'zz')

  def test_p2_shares_the_p1_bitmask_table(self):
    for func in ['du', 'lh', 'cv', 'vo', 'se', 'sp', 'sn', 'ss', 'tl', 'll', 'th']:
      assert apu.func_to_bitmask('p1', func) == apu.func_to_bitmask('p2', func)


class TestAtomOrdering:
  def test_natoms_counts_writes_since_the_last_wait(self):
    ndr = [('clock', synth.NTSC_CLOCK),
           ('apu', '02', '10'),
           ('apu', '03', '01'),
           ('wait', 10),
           ('apu', '02', '20')]
    ndf = [c for c in ndr_to_ndf(ndr) if c[0] == 'apu']
    assert [c[4] for c in ndf] == [0, 1, 1, 0]

  def test_wait_resets_the_atom_counter(self):
    ndr = [('clock', synth.NTSC_CLOCK)]
    for _ in range(3):
      ndr += [('apu', '02', '01'), ('wait', 1)]
    ndf = [c for c in ndr_to_ndf(ndr) if c[0] == 'apu']
    assert [c[4] for c in ndf] == [0, 0, 0]

  def test_ram_commands_are_dropped(self):
    ndr = [('clock', synth.NTSC_CLOCK), ('ram', 'c2', b'\x01\x02'),
           ('apu', '15', '01')]
    ndf = ndr_to_ndf(ndr)
    assert not [c for c in ndf if c[0] == 'ram']
    assert [c for c in ndf if c[0] == 'apu']

  def test_unknown_ndr_command_is_rejected(self):
    with pytest.raises(NotImplementedError):
      ndr_to_ndf([('clock', synth.NTSC_CLOCK), ('bogus',)])


class TestNdfToNdr:
  def test_round_trip_is_lossless(self, melody_vgm):
    ndr = vgm_to_ndr(melody_vgm)
    assert ndf_to_ndr(ndr_to_ndf(ndr)) == ndr

  def test_round_trip_is_lossless_for_all_channels(self, all_channel_plain_vgm):
    ndr = vgm_to_ndr(all_channel_plain_vgm)
    assert ndf_to_ndr(ndr_to_ndf(ndr)) == ndr

  def test_output_register_values_are_hex_text(self, melody_vgm):
    ndr = ndf_to_ndr(ndr_to_ndf(vgm_to_ndr(melody_vgm)))
    for comm in ndr:
      if comm[0] == 'apu':
        assert isinstance(comm[1], str) and len(comm[1]) == 2
        assert isinstance(comm[2], str) and len(comm[2]) == 2

  def test_partial_writes_merge_into_one_register_value(self):
    # Two fields of the same register, written between waits, must coalesce
    # into a single 0xb4 write holding both.
    ndf = [('clock', synth.NTSC_CLOCK),
           ('apu', 'p1', 'du', 3, 0, 0),
           ('apu', 'p1', 'vo', 15, 0, 0),
           ('wait', 1)]
    ndr = ndf_to_ndr(ndf)
    assert [c for c in ndr if c[0] == 'apu'] == [('apu', '00', 'cf')]

  def test_pending_writes_are_flushed_without_a_trailing_wait(self):
    ndf = [('clock', synth.NTSC_CLOCK), ('apu', 'ch', 'p1', 1, 0, 0)]
    assert ndf_to_ndr(ndf) == [('clock', synth.NTSC_CLOCK),
                               ('apu', '15', '01')]

  @pytest.mark.parametrize('ch,func,bad', [
      ('p1', 'du', 4),      # 2 bits
      ('p1', 'vo', 16),     # 4 bits
      ('p1', 'tl', 256),    # 8 bits
      ('ch', 'p1', 2),      # 1 bit
      ('tr', 'lr', 128),    # 7 bits
  ])
  def test_out_of_range_values_are_rejected(self, ch, func, bad):
    offset = apu.func_to_offset(ch, func)
    ndf = [('clock', synth.NTSC_CLOCK),
           ('apu', ch, func, bad, 0, offset)]
    with pytest.raises(ValueError, match='invalid value specified'):
      ndf_to_ndr(ndf)

  def test_negative_values_are_rejected(self):
    ndf = [('clock', synth.NTSC_CLOCK), ('apu', 'p1', 'vo', -1, 0, 0)]
    with pytest.raises(ValueError, match='invalid value specified'):
      ndf_to_ndr(ndf)

  def test_register_state_accumulates_across_waits(self):
    ndf = [('clock', synth.NTSC_CLOCK),
           ('apu', 'p1', 'vo', 15, 0, 0),
           ('wait', 1),
           ('apu', 'p1', 'du', 3, 0, 0),
           ('wait', 1)]
    ndr = ndf_to_ndr(ndf)
    # The second write must retain the volume set before the wait.
    assert [c for c in ndr if c[0] == 'apu'] == [
        ('apu', '00', '0f'), ('apu', '00', 'cf')]

  def test_unknown_ndf_command_is_rejected(self):
    with pytest.raises(NotImplementedError):
      ndf_to_ndr([('clock', synth.NTSC_CLOCK), ('bogus',)])
