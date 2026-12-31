"""Binary <-> textual primitives used by the VGM codecs.

Representation boundary (explicit, enforced by these helpers)
------------------------------------------------------------
There are exactly three representations in play, and every helper below
converts between two of them:

``binary``
    ``bytes`` (or any object supporting the buffer protocol, e.g.
    ``bytearray`` / ``memoryview``).  This is what a ``.vgm`` file is.

``hex text``
    A lowercase ASCII ``str`` of hex digits, two per byte, e.g. ``'b4'``.
    The NDR/NDF command streams store register addresses and values in
    this form, and ``nesmdb.vgm.nd_txt`` writes them out verbatim, so hex
    text is deliberately ``str`` and never ``bytes``.

``int``
    A plain Python ``int``.

Under Python 2 these distinctions were blurred: ``str`` was simultaneously
the binary type and the text type, and indexing a byte string produced a
one-character ``str`` rather than an ``int``.  The original implementation
relied on that, which is why the helpers here state their domain and range
explicitly.  In particular:

* ``b2c`` turns one byte of *binary* into an ``int``.
* ``c2b`` turns an ``int`` into one byte of *binary* (under Python 2 the
  original ``struct.pack('B', x)[0]`` happened to do this; under Python 3
  the same expression yields an ``int``, which silently corrupted every
  caller).
* ``b2h`` / ``b2p`` / ``offset`` return *hex text*, matching Python 2.
  ``binascii.hexlify`` returns ``bytes`` on Python 3, so the result is
  decoded here rather than at each of the ~20 call sites that compare it
  against ``str`` literals.

Slicing rules for callers
-------------------------
``vgm[i]`` is an ``int`` on Python 3 but was a one-byte ``str`` on
Python 2.  Callers that want one byte of binary must slice
(``vgm[i:i + 1]``), never index.
"""

import binascii
import struct

__all__ = [
    'b2h', 'h2b',
    'b2lu', 'b2bu', 'i2lub', 'i2bub',
    'b2lus', 'b2bus', 'i2lusb', 'i2busb',
    'b2c', 'c2b',
    'b2p', 'offset', 'read',
]


# -- binary <-> hex text ----------------------------------------------------

def b2h(x):
  """binary -> lowercase hex text (``str``)."""
  return binascii.hexlify(x).decode('ascii')


def h2b(x):
  """hex text -> binary (``bytes``).  Also accepts ASCII ``bytes``."""
  return binascii.unhexlify(x)


# -- binary <-> 4-byte ([l]ittle/[b]ig endian) unsigned ints -----------------

def b2lu(x):
  """4 bytes of binary, little endian -> ``int``."""
  return struct.unpack('<I', x)[0]


def b2bu(x):
  """4 bytes of binary, big endian -> ``int``."""
  return struct.unpack('>I', x)[0]


def i2lub(x):
  """``int`` -> 4 bytes of binary, little endian."""
  return struct.pack('<I', x)


def i2bub(x):
  """``int`` -> 4 bytes of binary, big endian."""
  return struct.pack('>I', x)


# -- binary <-> 2-byte ([l]ittle/[b]ig endian) unsigned shorts ---------------

def b2lus(x):
  """2 bytes of binary, little endian -> ``int``."""
  return struct.unpack('<H', x)[0]


def b2bus(x):
  """2 bytes of binary, big endian -> ``int``."""
  return struct.unpack('>H', x)[0]


def i2lusb(x):
  """``int`` -> 2 bytes of binary, little endian."""
  return struct.pack('<H', x)


def i2busb(x):
  """``int`` -> 2 bytes of binary, big endian."""
  return struct.pack('>H', x)


# -- binary <-> single byte -------------------------------------------------

def b2c(x):
  """One byte of binary -> ``int`` in ``[0, 255]``."""
  return struct.unpack('B', x)[0]


def c2b(x):
  """``int`` in ``[0, 255]`` -> one byte of binary (``bytes`` of length 1)."""
  return struct.pack('B', x)


# -- pointer arithmetic (operates on hex text) ------------------------------

def b2p(x):
  """4 bytes of binary, little endian -> big-endian hex text pointer."""
  return b2h(i2bub(b2lu(x)))


def offset(x, y):
  """Add ``int`` ``y`` to hex text pointer ``x``, returning hex text."""
  return b2h(i2bub(b2bu(h2b(x)) + y))


def read(x, y):
  """Slice binary ``x`` from the position named by hex text pointer ``y``."""
  return x[b2bu(h2b(y)):]
