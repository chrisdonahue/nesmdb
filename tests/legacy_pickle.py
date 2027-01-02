"""Hand-assembled Python 2 pickles, for legacy compatibility fixtures.

Python 3 cannot *write* a Python 2 ``str``: ``pickle.dumps(b'...')`` emits
``SHORT_BINBYTES`` (or a ``codecs.encode`` call), never ``SHORT_BINSTRING``.
To test that NES-MDB still reads pickles produced by the original Python 2
package we therefore emit protocol-2 opcodes directly.

Opcodes used (see ``pickletools``):

    \\x80 \\x02      PROTO 2
    ]              EMPTY_LIST
    (              MARK
    e              APPENDS
    U <n> <bytes>  SHORT_BINSTRING   -- a Python 2 ``str``
    X <n:4> <utf8> BINUNICODE        -- a Python 2 ``unicode``
    K <n>          BININT1
    J <n:4>        BININT (signed)
    \\x86           TUPLE2
    \\x87           TUPLE3
    .              STOP

No NES-MDB corpus file is involved; the payloads are built from the
synthetic fixtures in ``synth.py``.
"""

import struct

__all__ = ['py2_str', 'py2_unicode', 'py2_int', 'py2_tuple', 'py2_list',
           'ndr_to_py2_pickle']


def py2_str(value):
  """A Python 2 ``str`` (bytes without an encoding). Accepts str or bytes.

  Emits SHORT_BINSTRING for payloads under 256 bytes and BINSTRING
  (``T`` + 4-byte little-endian length) above that, exactly as Python 2's
  protocol-2 pickler did.
  """
  if isinstance(value, str):
    value = value.encode('latin-1')
  if len(value) < 256:
    return b'U' + bytes([len(value)]) + value
  return b'T' + struct.pack('<I', len(value)) + value


def py2_unicode(value):
  """A Python 2 ``unicode`` object."""
  encoded = value.encode('utf-8')
  return b'X' + struct.pack('<I', len(encoded)) + encoded


def py2_int(value):
  if 0 <= value < 256:
    return b'K' + bytes([value])
  return b'J' + struct.pack('<i', value)


def py2_tuple(items):
  if len(items) == 2:
    return b''.join(items) + b'\x86'
  if len(items) == 3:
    return b''.join(items) + b'\x87'
  raise ValueError('only 2- and 3-tuples are needed here')


def py2_list(items):
  return b'\x80\x02' + b']' + b'(' + b''.join(items) + b'e' + b'.'


def ndr_to_py2_pickle(ndr):
  """Re-encode an NDR command list the way Python 2 would have pickled it.

  Command names and hex register fields become ``SHORT_BINSTRING`` (Python 2
  ``str``), which is what makes the resulting file a genuine legacy fixture.
  """
  items = []
  for comm in ndr:
    if comm[0] == 'clock':
      items.append(py2_tuple([py2_str('clock'), py2_int(comm[1])]))
    elif comm[0] == 'wait':
      items.append(py2_tuple([py2_str('wait'), py2_int(comm[1])]))
    elif comm[0] == 'apu':
      items.append(py2_tuple(
          [py2_str('apu'), py2_str(comm[1]), py2_str(comm[2])]))
    elif comm[0] == 'ram':
      items.append(py2_tuple(
          [py2_str('ram'), py2_str(comm[1]), py2_str(comm[2])]))
    else:
      raise ValueError(comm[0])
  return py2_list(items)
