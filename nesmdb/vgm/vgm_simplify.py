"""VGM simplification and shortening.

``vgm_simplify`` rewrites a VGM in place (byte level, never re-serialized)
so that only the NES APU registers of interest remain:

* loop point, loop sample count and global rate fields are zeroed
* the clock field is stripped of its FDS / dual-chip flag bits
* volume / loop-base / loop-modifier bytes (0x7c..0x7f) are zeroed
* writes to filtered channels, to expansion chips (0x54, 0xa0) and
  data blocks (0x67) are deleted, and the EOF offset is corrected

Because it edits the byte stream directly, the header, command ordering,
wait durations and total sample count of the surviving commands are
preserved exactly.
"""

from nesmdb.vgm.bintypes import b2h, b2lu, i2lub
from nesmdb.vgm.vgm_ndr import ndr_to_vgm, vgm_to_ndr

# Where the original implementation assumes VGM command data begins.  Every
# VGM 1.61 file written by NES-MDB (and by ndr_to_vgm) uses a 0xc0 header.
_DATA_START = 0xc0


def vgm_simplify(vgm, nop1=False, nop2=False, notr=False, nono=False, nodm=True):
  """Return ``(simplified_vgm_bytes, n_deleted_commands)``."""
  # Clear loop
  vgm = bytearray(vgm)
  if len(vgm) < _DATA_START:
    raise ValueError(
        'VGM file is too short ({} bytes) to contain a 0xc0-byte header'.format(
            len(vgm)))
  vgm[0x1c:0x20] = i2lub(0)
  vgm[0x20:0x24] = i2lub(0)
  vgm[0x24:0x28] = i2lub(0)

  # Simplify rate
  clock = b2lu(bytes(vgm[0x84:0x88])) & 0x3fffffff
  vgm[0x84:0x88] = i2lub(clock)

  # Clear volume
  vgm[0x7c:0x80] = i2lub(0)

  # Filter out some channels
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

  # Gather writes to DMC and expansion chips
  i = _DATA_START
  delidxs = []
  delcmds = 0
  while True:
    if i >= len(vgm):
      raise ValueError(
          'Truncated VGM data: ran off the end at offset {} without finding '
          'an end-of-sound-data (0x66) command'.format(i))
    bhex = b2h(vgm[i:i + 1])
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
      if i + 7 > len(vgm):
        raise ValueError(
            'Truncated VGM data: data block header at offset {} is '
            'incomplete'.format(i))
      data_size = b2lu(bytes(vgm[i + 3:i + 7]))
      delidxs.extend(range(i, i + 3 + 4 + data_size))
      delcmds += 1
      i += 3 + 4 + data_size
    elif bhex[0] == '7':
      i += 1
    elif bhex == 'a0':
      delidxs.extend(range(i, i + 3))
      i += 3
    elif bhex == 'b4':
      if i + 3 > len(vgm):
        raise ValueError(
            'Truncated VGM data: APU write at offset {} is incomplete'.format(i))
      arg1hex = b2h(vgm[i + 1:i + 2])
      if arg1hex not in valid_registers:
        delidxs.extend(range(i, i + 3))
        delcmds += 1
      i += 3
    else:
      context = b2h(vgm[i - 8:i + 8])
      raise NotImplementedError('Unknown VGM command {}, context {}'.format(bhex, context))

  # Delete these extracurricular writes
  for i in sorted(delidxs, reverse=True):
    del vgm[i]
  eof_offset = b2lu(bytes(vgm[0x04:0x08]))
  eof_offset -= len(delidxs)
  vgm[0x04:0x08] = i2lub(eof_offset)

  return bytes(vgm), delcmds


def vgm_shorten(vgm, nmax, start=None):
  """Keep at most ``nmax`` NDR commands, optionally skipping the first ``start``."""
  ndr = vgm_to_ndr(vgm)

  meta = ndr[:1]
  ndr = ndr[1:]

  if start is not None:
    ndr = ndr[start:]
  ndr = ndr[:nmax]

  vgm = ndr_to_vgm(meta + ndr)

  return vgm
