"""Synthetic VGM / APU test fixtures.

Everything here is constructed from the VGM 1.61 file format specification
and the NES APU register map -- no NES-MDB corpus file, no commercial game
music and no third-party recording is used or required. Keeping the builder
independent of ``nesmdb`` is deliberate: the tests compare ``nesmdb`` output
against bytes assembled here, so a bug in the library cannot hide behind the
fixture.

VGM 1.61 header fields used (little endian, offsets from file start):

    0x00  'Vgm ' magic
    0x04  EOF offset, relative to 0x04
    0x08  version (0x00000161)
    0x14  GD3 tag offset, relative to 0x14 (0 = absent)
    0x18  total number of 44.1 kHz samples
    0x1c  loop offset, relative to 0x1c (0 = no loop)
    0x20  loop sample count
    0x24  global rate (must be 0 for this parser)
    0x34  VGM data offset, relative to 0x34
    0x7c  volume modifier (1 byte)
    0x7e  loop base (1 byte)
    0x7f  loop modifier (1 byte)
    0x84  NES APU clock rate, with FDS (bit 31) and dual-chip (bit 30) flags

Commands emitted: 0x61 (long wait), 0x62 (1/60 s = 735 samples), 0x63
(1/50 s = 882 samples), 0x66 (end of sound data), 0x67 0x66 tt (data
block), 0x7n (short wait of n+1 samples), 0xb4 rr vv (NES APU write),
0x54 / 0xa0 (expansion-chip writes, used to exercise filtering).
"""

import struct

__all__ = [
    'NTSC_CLOCK', 'NTSC_CLOCK_ALT', 'PAL_CLOCK', 'HEADER_LEN', 'DATA_START',
    'apu', 'wait', 'wait_ntsc_frame', 'wait_pal_frame', 'wait_short',
    'data_block', 'ym2612_write', 'ay8910_write',
    'build_vgm', 'count_samples',
    'simple_melody_commands', 'all_channel_commands', 'score_melody_commands',
    'SCORE_NOTES',
]

#: NES APU clock rates the parser accepts.
NTSC_CLOCK = 1789773
NTSC_CLOCK_ALT = 1789772
PAL_CLOCK = 1662607

#: Header length / data start used by NES-MDB VGMs.
HEADER_LEN = 0xc0
DATA_START = 0xc0


# -- command builders -------------------------------------------------------

def apu(reg, val):
  """NES APU register write: ``0xb4 rr vv``."""
  return bytes([0xb4, reg, val])


def wait(nsamps):
  """Long wait: ``0x61 nn nn`` (0..65535 samples)."""
  if not 0 <= nsamps <= 0xffff:
    raise ValueError('long wait out of range: {}'.format(nsamps))
  return b'\x61' + struct.pack('<H', nsamps)


def wait_ntsc_frame():
  """``0x62`` -- wait 735 samples (1/60 s)."""
  return b'\x62'


def wait_pal_frame():
  """``0x63`` -- wait 882 samples (1/50 s)."""
  return b'\x63'


def wait_short(nsamps):
  """``0x7n`` -- wait ``nsamps`` samples, where ``1 <= nsamps <= 16``."""
  if not 1 <= nsamps <= 16:
    raise ValueError('short wait out of range: {}'.format(nsamps))
  return bytes([0x70 | (nsamps - 1)])


def data_block(payload, block_type=0xc2):
  """``0x67 0x66 tt ssssssss <payload>`` -- a VGM data block."""
  return (bytes([0x67, 0x66, block_type])
          + struct.pack('<I', len(payload))
          + bytes(payload))


def ym2612_write(port, val):
  """``0x54 aa dd`` -- YM2612 write; NES-MDB strips these."""
  return bytes([0x54, port, val])


def ay8910_write(reg, val):
  """``0xa0 aa dd`` -- AY8910 write; NES-MDB strips these."""
  return bytes([0xa0, reg, val])


# -- sample accounting ------------------------------------------------------

def count_samples(data):
  """Total 44.1 kHz samples waited by a command stream, stopping at 0x66."""
  nsamps = 0
  i = 0
  while i < len(data):
    b = data[i]
    if b == 0x61:
      nsamps += struct.unpack('<H', data[i + 1:i + 3])[0]
      i += 3
    elif b == 0x62:
      nsamps += 735
      i += 1
    elif b == 0x63:
      nsamps += 882
      i += 1
    elif b == 0x66:
      break
    elif b == 0x67:
      size = struct.unpack('<I', data[i + 3:i + 7])[0]
      i += 7 + size
    elif 0x70 <= b <= 0x7f:
      nsamps += (b & 0x0f) + 1
      i += 1
    elif b in (0x54, 0xa0, 0xb4):
      i += 3
    else:
      raise ValueError('unknown command 0x{:02x} at {}'.format(b, i))
  return nsamps


# -- file builder -----------------------------------------------------------

def build_vgm(commands,
              clock=NTSC_CLOCK,
              gd3_offset=0,
              loop_offset=0,
              loop_nsamps=0,
              global_rate=0,
              volume=0,
              loop_base=0,
              loop_modifier=0,
              total_nsamps=None,
              eof_offset=None,
              version=0x161,
              terminate=True,
              magic=b'Vgm '):
  """Assemble a complete VGM 1.61 file.

  ``commands`` is an iterable of command byte strings (see the builders
  above). An ``0x66`` end-of-sound-data command is appended unless
  ``terminate=False``.

  ``total_nsamps`` and ``eof_offset`` default to the correct values; pass
  them explicitly to build a deliberately malformed file.
  """
  data = b''.join(commands)
  if terminate:
    data += b'\x66'

  hdr = bytearray(HEADER_LEN)
  hdr[0x00:0x04] = magic
  hdr[0x08:0x0c] = struct.pack('<I', version)
  hdr[0x14:0x18] = struct.pack('<I', gd3_offset)
  hdr[0x1c:0x20] = struct.pack('<I', loop_offset)
  hdr[0x20:0x24] = struct.pack('<I', loop_nsamps)
  hdr[0x24:0x28] = struct.pack('<I', global_rate)
  hdr[0x34:0x38] = struct.pack('<I', DATA_START - 0x34)
  hdr[0x7c] = volume
  hdr[0x7e] = loop_base
  hdr[0x7f] = loop_modifier
  hdr[0x84:0x88] = struct.pack('<I', clock)

  if total_nsamps is None:
    total_nsamps = count_samples(data)
  hdr[0x18:0x1c] = struct.pack('<I', total_nsamps)

  vgm = bytearray(bytes(hdr) + data)
  if eof_offset is None:
    eof_offset = len(vgm) - 0x04
  vgm[0x04:0x08] = struct.pack('<I', eof_offset)
  return bytes(vgm)


# -- reusable command streams ----------------------------------------------

def simple_melody_commands():
  """A short pulse-1 melody: enable channels, play three notes, release.

  Exercises channel status (0x15), frame counter (0x17), pulse 1 registers
  (0x00..0x03) and every wait command form.
  """
  return [
      apu(0x17, 0x40),        # frame counter: 4-step, IRQ inhibited
      apu(0x15, 0x0f),        # enable p1, p2, tr, no
      apu(0x00, 0xbf),        # p1: duty 2, halt, constant volume 15
      apu(0x01, 0x08),        # p1: sweep off, negate set (keeps low notes audible)
      apu(0x02, 0xfd),        # p1 timer low  -> timer 0x0fd = 253 (~440 Hz, A4)
      apu(0x03, 0x08),        # p1 timer high 0, length counter load 1
      wait_ntsc_frame(),
      apu(0x02, 0x9f),
      apu(0x03, 0x09),
      wait(2000),
      apu(0x02, 0x7e),
      apu(0x03, 0x0a),
      wait_short(16),
      wait_pal_frame(),
      apu(0x15, 0x00),        # all channels off
      wait_short(1),
  ]


#: Note table for score fixtures: (timer_low, timer_high_byte, expected MIDI).
#: Timers chosen so that clock/(16*(timer+1)) lands close to an equal-tempered
#: pitch; the MIDI numbers are what rawsco_to_exprsco must produce for NTSC.
SCORE_NOTES = [
    (0xfd, 0x00, 69),   # timer 253  -> 440.4 Hz -> A4
    (0x9f, 0x01, 60),   # timer 415  -> 268.9 Hz -> C4
    (0x7e, 0x02, 53),   # timer 638  -> 175.1 Hz -> F3
    (0x54, 0x01, 64),   # timer 340  -> 328.0 Hz -> E4
]


def score_melody_commands(samples_per_note=5512):
  """A pulse-1 melody long enough to survive downsampling to ~24 frames/s.

  Four notes of ``samples_per_note`` samples each.  With the default the
  piece is 22048 samples (0.5 s), which downsamples to 12 frames at 24 Hz,
  three per note.
  """
  cmds = [
      apu(0x17, 0x40),
      apu(0x15, 0x0f),
      apu(0x00, 0xbf),   # duty 2, halt, constant volume 15
      apu(0x01, 0x08),   # sweep off, negate (keeps low notes audible)
  ]
  for tl, th, _ in SCORE_NOTES:
    cmds += [apu(0x02, tl), apu(0x03, th | 0x08)]
    remaining = samples_per_note
    while remaining > 0:
      chunk = min(remaining, 0xffff)
      cmds.append(wait(chunk))
      remaining -= chunk
  cmds.append(apu(0x15, 0x00))
  return cmds


def all_channel_commands(include_filtered=True):
  """Writes touching every channel NES-MDB models, plus DMC.

  ``include_filtered=True`` additionally emits YM2612 (0x54) and AY8910
  (0xa0) writes. ``vgm_to_ndr`` deliberately rejects those commands, so
  such a stream must be passed through ``vgm_simplify`` first; that is the
  behaviour the simplifier tests exercise.
  """
  filtered = [
      # expansion chips (always filtered)
      ym2612_write(0x28, 0xf0),
      ay8910_write(0x07, 0x38),
  ] if include_filtered else []
  return [
      apu(0x17, 0x40),
      apu(0x15, 0x1f),
      # pulse 1
      apu(0x00, 0x9f), apu(0x01, 0x08), apu(0x02, 0xc9), apu(0x03, 0x08),
      # pulse 2
      apu(0x04, 0x5f), apu(0x05, 0x08), apu(0x06, 0x42), apu(0x07, 0x09),
      # triangle
      apu(0x08, 0xff), apu(0x0a, 0x1b), apu(0x0b, 0x08),
      # noise
      apu(0x0c, 0x3f), apu(0x0e, 0x05), apu(0x0f, 0x08),
      # DMC (filtered out by vgm_simplify's nodm default)
      apu(0x10, 0x0f), apu(0x11, 0x40), apu(0x12, 0x00), apu(0x13, 0x10),
      *filtered,
      wait(4410),
      apu(0x15, 0x00),
      wait(441),
  ]
