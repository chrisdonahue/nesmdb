"""Byte-for-byte parity with the original Python 2 implementation.

The two functions that emit VGM bytes -- ``ndr_to_vgm`` and ``vgm_simplify``
-- were rewritten around ``bytearray`` instead of Python 2's
list-of-one-character-strings. This module re-implements both the way the
original did, substituting latin-1 ``str`` for Python 2 ``str`` (a lossless
byte<->codepoint mapping, so the arithmetic and slicing behave identically),
and asserts the modern implementation produces exactly the same bytes.

The reference transcriptions below are deliberately literal, including the
quirks: the zero-length ``0x61 00 00`` wait emitted for ``('wait', 0)``, the
hardcoded ``0xc0`` data start, and the EOF-offset adjustment by the count of
deleted bytes rather than by recomputation.
"""

import struct

import pytest

import synth
from nesmdb.vgm import ndr_to_vgm, vgm_simplify, vgm_to_ndr

# --- Python 2 reference implementations -----------------------------------

_i2lub = lambda x: struct.pack('<I', x).decode('latin-1')
_i2lusb = lambda x: struct.pack('<H', x).decode('latin-1')
_c2b = lambda x: struct.pack('B', x).decode('latin-1')
_b2h = lambda x: x.encode('latin-1').hex()
_b2lu = lambda x: struct.unpack('<I', x.encode('latin-1'))[0]
_h2b = lambda x: bytes.fromhex(x).decode('latin-1')


def py2_ndr_to_vgm(ndr):
  assert ndr[0][0] == 'clock'
  clock = ndr[0][1]
  ndr = ndr[1:]

  EMPTYBYTE = _i2lub(0)
  flatten = lambda v: list(''.join(v))
  vgm = flatten([EMPTYBYTE] * 48)

  vgm[:0x04] = [_c2b(c) for c in [0x56, 0x67, 0x6d, 0x20]]
  vgm[0x08:0x0c] = _i2lub(0x161)
  vgm[0x84:0x88] = _i2lub(clock)
  vgm[0x34:0x38] = _i2lub(0xc0 - 0x34)

  wait_sum = 0
  for comm in ndr:
    itype = comm[0]
    if itype == 'wait':
      amt = comm[1]
      wait_sum += amt
      while amt > 65535:
        vgm.append(_c2b(0x61))
        vgm.append(_i2lusb(65535))
        amt -= 65535
      vgm.append(_c2b(0x61))
      vgm.append(_i2lusb(amt))
    elif itype == 'apu':
      vgm.append(_c2b(0xb4))
      vgm.append(_h2b(comm[1]))
      vgm.append(_h2b(comm[2]))
    else:
      raise NotImplementedError()

  vgm.append(_c2b(0x66))
  vgm = flatten(vgm)
  vgm[0x18:0x1c] = _i2lub(wait_sum)
  vgm[0x04:0x08] = _i2lub(len(vgm) - 0x04)
  return ''.join(vgm).encode('latin-1')


def py2_vgm_simplify(vgm, nop1=False, nop2=False, notr=False, nono=False,
                     nodm=True):
  vgm = list(vgm.decode('latin-1'))
  vgm[0x1c:0x20] = _i2lub(0)
  vgm[0x20:0x24] = _i2lub(0)
  vgm[0x24:0x28] = _i2lub(0)

  clock = _b2lu(''.join(vgm[0x84:0x88])) & 0x3fffffff
  vgm[0x84:0x88] = _i2lub(clock)

  vgm[0x7c:0x80] = _i2lub(0)

  valid_registers = ['15', '17']
  if not nop1:
    valid_registers.extend(['00', '01', '02', '03'])
  if not nop2:
    valid_registers.extend(['04', '05', '06', '07'])
  if not notr:
    valid_registers.extend(['08', '09', '0a', '0b'])
  if not nono:
    valid_registers.extend(['0c', '0d', '0e', '0f'])
  if not nodm:
    valid_registers.extend(['10', '11', '12', '13'])
  valid_registers = set(valid_registers)

  i = 0xc0
  delidxs = []
  delcmds = 0
  while True:
    bhex = _b2h(vgm[i])
    if bhex == '54':
      delidxs.extend(range(i, i + 3))
      i += 3
    elif bhex == '61':
      i += 3
    elif bhex == '62' or bhex == '63':
      i += 1
    elif bhex == '66':
      break
    elif bhex == '67':
      data_size = _b2lu(''.join(vgm[i + 3:i + 7]))
      delidxs.extend(range(i, i + 3 + 4 + data_size))
      delcmds += 1
      i += 3 + 4 + data_size
    elif bhex[0] == '7':
      i += 1
    elif bhex == 'a0':
      delidxs.extend(range(i, i + 3))
      i += 3
    elif bhex == 'b4':
      if _b2h(vgm[i + 1]) not in valid_registers:
        delidxs.extend(range(i, i + 3))
        delcmds += 1
      i += 3
    else:
      raise NotImplementedError(bhex)

  for i in sorted(delidxs, reverse=True):
    del vgm[i]
  eof_offset = _b2lu(''.join(vgm[0x04:0x08]))
  eof_offset -= len(delidxs)
  vgm[0x04:0x08] = _i2lub(eof_offset)

  return ''.join(vgm).encode('latin-1'), delcmds


# --- Fixtures --------------------------------------------------------------

COMMAND_STREAMS = {
    'melody': synth.simple_melody_commands(),
    'all_channels': synth.all_channel_commands(),
    'all_channels_plain': synth.all_channel_commands(include_filtered=False),
    'score_melody': synth.score_melody_commands(samples_per_note=441),
    'data_block': [synth.apu(0x15, 0x0f), synth.data_block(bytes(range(48))),
                   synth.wait(100)],
    'every_wait_form': [synth.apu(0x15, 0x01), synth.wait_short(1),
                        synth.wait_short(16), synth.wait_ntsc_frame(),
                        synth.wait_pal_frame(), synth.wait(0),
                        synth.wait(65535)],
}

FILTER_FLAGS = [
    {},
    {'nodm': False},
    {'nop1': True},
    {'nop2': True},
    {'notr': True},
    {'nono': True},
    {'nop1': True, 'nop2': True, 'notr': True, 'nono': True},
]


class TestNdrToVgmParity:
  # 'all_channels' carries 0x54/0xa0 writes that vgm_to_ndr rejects, and
  # 'data_block' produces a ('ram', ...) command that ndr_to_vgm cannot
  # serialize; both are covered by the vgm_simplify parity tests below.
  SERIALIZABLE = sorted(set(COMMAND_STREAMS) - {'all_channels', 'data_block'})

  @pytest.mark.parametrize('name', SERIALIZABLE)
  def test_matches_python2_bytes(self, name):
    ndr = vgm_to_ndr(synth.build_vgm(COMMAND_STREAMS[name]))
    assert ndr_to_vgm(ndr) == py2_ndr_to_vgm(ndr)

  def test_simplified_all_channel_stream_matches_python2_bytes(self):
    simple, _ = vgm_simplify(synth.build_vgm(
        synth.all_channel_commands()))
    ndr = vgm_to_ndr(simple)
    assert ndr_to_vgm(ndr) == py2_ndr_to_vgm(ndr)

  @pytest.mark.parametrize('ndr', [
      [('clock', synth.NTSC_CLOCK)],
      [('clock', synth.NTSC_CLOCK_ALT), ('wait', 0)],
      [('clock', synth.PAL_CLOCK), ('wait', 1)],
      [('clock', synth.NTSC_CLOCK), ('wait', 65535)],
      [('clock', synth.NTSC_CLOCK), ('wait', 65536)],
      [('clock', synth.NTSC_CLOCK), ('wait', 131070)],
      [('clock', synth.NTSC_CLOCK), ('wait', 131071)],
      [('clock', synth.NTSC_CLOCK), ('wait', 200000), ('apu', 'ff', '00')],
      [('clock', synth.NTSC_CLOCK), ('apu', '00', 'ff'), ('apu', '15', '0f')],
  ], ids=lambda n: repr(n[1:]) or 'clock-only')
  def test_edge_cases_match_python2_bytes(self, ndr):
    assert ndr_to_vgm(ndr) == py2_ndr_to_vgm(ndr)

  def test_zero_wait_still_emits_a_zero_length_wait_command(self):
    """Preserved quirk: ('wait', 0) writes 0x61 00 00, as it always did."""
    vgm = ndr_to_vgm([('clock', synth.NTSC_CLOCK), ('wait', 0)])
    assert vgm[0xc0:] == b'\x61\x00\x00\x66'
    assert vgm == py2_ndr_to_vgm([('clock', synth.NTSC_CLOCK), ('wait', 0)])


class TestVgmSimplifyParity:
  @pytest.mark.parametrize('name', sorted(COMMAND_STREAMS))
  @pytest.mark.parametrize('flags', FILTER_FLAGS,
                           ids=lambda f: '-'.join(sorted(f)) or 'defaults')
  def test_matches_python2_bytes(self, name, flags):
    vgm = synth.build_vgm(COMMAND_STREAMS[name])
    assert vgm_simplify(vgm, **flags) == py2_vgm_simplify(vgm, **flags)

  @pytest.mark.parametrize('clock', [
      synth.NTSC_CLOCK,
      synth.PAL_CLOCK,
      synth.NTSC_CLOCK | 0x80000000,
      synth.NTSC_CLOCK | 0x40000000,
  ])
  def test_clock_flag_handling_matches_python2(self, clock):
    vgm = synth.build_vgm(synth.simple_melody_commands(), clock=clock)
    assert vgm_simplify(vgm) == py2_vgm_simplify(vgm)

  def test_header_field_clearing_matches_python2(self):
    vgm = synth.build_vgm(
        [synth.apu(0x15, 0x0f), synth.wait(100)],
        loop_offset=0x30, loop_nsamps=50, global_rate=60,
        volume=0x20, loop_base=0x03, loop_modifier=0x04, gd3_offset=0)
    assert vgm_simplify(vgm) == py2_vgm_simplify(vgm)
