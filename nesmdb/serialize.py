"""Pickle helpers, including tolerant loading of legacy Python 2 pickles.

.. warning::

   **Pickle is not a safe format.** Unpickling executes arbitrary code
   contained in the stream. Only load ``.pkl`` files you produced yourself
   or obtained from a source you trust; the NES-MDB corpus is distributed
   as pickles, so treat the archive you downloaded with the same care you
   would give any executable. These helpers add no sandboxing and cannot:
   there is no safe way to unpickle untrusted input. If you need to accept
   files from third parties, convert them to the ``.txt`` representation
   (``nesmdb_convert ndr_to_txt``) and exchange that instead.

Legacy compatibility
--------------------
NES-MDB 0.1.x ran on Python 2, where ``str`` was the binary type. A pickle
written then stores NDR register addresses such as ``'15'`` as Python 2
``str``. Python 3 decodes those with ``encoding='ASCII'`` by default, which
is correct for the hex-text fields, but raises ``UnicodeDecodeError`` on
any genuinely binary payload (the ``('ram', 'c2', <bytes>)`` command).
:func:`load` retries such files with ``encoding='latin-1'``, a lossless
byte<->codepoint mapping, and :func:`normalize_legacy_nd` converts the
resulting ``str`` payloads back to ``bytes``.
"""

import pickle

__all__ = ['load', 'loads', 'dump', 'dumps', 'normalize_legacy_nd',
           'PICKLE_PROTOCOL']

#: Protocol used when writing. 4 is readable by every supported Python and,
#: unlike 5, does not depend on out-of-band buffer support.
PICKLE_PROTOCOL = 4


def loads(data):
  """Unpickle ``bytes``, falling back to Python 2 string semantics.

  See the module docstring for the security caveat.
  """
  try:
    return pickle.loads(data)
  except UnicodeDecodeError:
    # A Python 2 pickle carrying a non-ASCII `str` (i.e. real binary data).
    return pickle.loads(data, encoding='latin-1')


def load(f):
  """Unpickle from a binary file object, with the same fallback as :func:`loads`."""
  start = f.tell() if f.seekable() else None
  try:
    return pickle.load(f)
  except UnicodeDecodeError:
    if start is None:
      raise
    f.seek(start)
    return pickle.load(f, encoding='latin-1')


def dumps(obj):
  return pickle.dumps(obj, protocol=PICKLE_PROTOCOL)


def dump(obj, f):
  pickle.dump(obj, f, protocol=PICKLE_PROTOCOL)


def normalize_legacy_nd(nd):
  """Repair an NDR/NDF list loaded from a Python 2 pickle with ``latin-1``.

  Only ``('ram', <type>, <payload>)`` commands are affected: their payload
  is binary and comes back as ``str``. Register addresses and values are
  hex text in both Python 2 and Python 3 and are left alone.
  """
  out = []
  for comm in nd:
    if comm and comm[0] == 'ram' and len(comm) >= 3 and isinstance(comm[2], str):
      comm = comm[:2] + (comm[2].encode('latin-1'),) + tuple(comm[3:])
    out.append(comm)
  return out
