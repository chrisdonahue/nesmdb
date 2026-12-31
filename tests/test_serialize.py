"""Serialization: modern pickles and trusted legacy Python 2 pickles."""

import io
import pickle

import numpy as np
import pytest

import legacy_pickle as L
import synth
from nesmdb import serialize
from nesmdb.score import ndf_to_rawsco, rawsco_to_exprsco
from nesmdb.vgm import ndr_to_ndf, ndr_to_vgm, vgm_to_ndr


@pytest.fixture
def ndr(melody_vgm):
  return vgm_to_ndr(melody_vgm)


class TestModernRoundTrip:
  def test_ndr_round_trips(self, ndr):
    assert serialize.loads(serialize.dumps(ndr)) == ndr

  def test_ndf_round_trips(self, ndr):
    ndf = ndr_to_ndf(ndr)
    assert serialize.loads(serialize.dumps(ndf)) == ndf

  def test_score_arrays_round_trip(self, score_exprsco):
    out = serialize.loads(serialize.dumps(score_exprsco))
    assert out[0] == score_exprsco[0]
    assert out[1] == score_exprsco[1]
    assert np.array_equal(out[2], score_exprsco[2])
    assert out[2].dtype == score_exprsco[2].dtype

  def test_file_round_trip(self, ndr):
    buf = io.BytesIO()
    serialize.dump(ndr, buf)
    buf.seek(0)
    assert serialize.load(buf) == ndr

  def test_protocol_is_pinned(self, ndr):
    assert serialize.PICKLE_PROTOCOL == 4
    assert serialize.dumps(ndr)[:2] == b'\x80\x04'

  def test_binary_ram_payloads_survive(self):
    nd = [('clock', synth.NTSC_CLOCK), ('ram', 'c2', bytes(range(256)))]
    out = serialize.loads(serialize.dumps(nd))
    assert out[1][2] == bytes(range(256))
    assert isinstance(out[1][2], bytes)


class TestLegacyPython2Pickles:
  """Synthetic Python 2 pickles, assembled opcode by opcode."""

  def test_fixture_really_uses_python2_str_opcodes(self, ndr):
    data = L.ndr_to_py2_pickle(ndr)
    # SHORT_BINSTRING is the Python 2 `str` opcode; SHORT_BINBYTES is not
    # present, which is what makes this a legacy fixture rather than a
    # Python 3 pickle of bytes.
    assert b'U\x05clock' in data
    assert b'\x8f' not in data[:2]
    assert data[:2] == b'\x80\x02'

  def test_ascii_fields_load_as_text(self, ndr):
    out = serialize.loads(L.ndr_to_py2_pickle(ndr))
    assert out == ndr
    for comm in out:
      if comm[0] == 'apu':
        assert isinstance(comm[1], str)

  def test_legacy_ndr_is_still_serializable_to_vgm(self, ndr, melody_vgm):
    out = serialize.loads(L.ndr_to_py2_pickle(ndr))
    assert ndr_to_vgm(out) == ndr_to_vgm(ndr)

  def test_binary_payload_falls_back_to_latin1(self):
    payload = bytes(range(256))
    nd = [('clock', synth.NTSC_CLOCK),
          ('ram', 'c2', payload.decode('latin-1')),
          ('wait', 5)]
    data = L.ndr_to_py2_pickle(nd)

    # The strict default cannot decode it...
    with pytest.raises(UnicodeDecodeError):
      pickle.loads(data)

    # ...but serialize.loads retries with latin-1.
    out = serialize.loads(data)
    assert out[0] == ('clock', synth.NTSC_CLOCK)
    assert out[2] == ('wait', 5)
    assert isinstance(out[1][2], str)
    assert len(out[1][2]) == 256

  def test_normalize_restores_binary_payloads(self):
    payload = bytes(range(256))
    nd = [('clock', synth.NTSC_CLOCK),
          ('ram', 'c2', payload.decode('latin-1'))]
    out = serialize.normalize_legacy_nd(serialize.loads(L.ndr_to_py2_pickle(nd)))
    assert isinstance(out[1][2], bytes)
    assert out[1][2] == payload

  def test_normalize_leaves_modern_commands_alone(self, ndr):
    nd = list(ndr) + [('ram', 'c2', b'\x00\x01')]
    assert serialize.normalize_legacy_nd(nd) == nd

  def test_file_fallback_rewinds(self):
    payload = bytes(range(256))
    data = L.ndr_to_py2_pickle(
        [('ram', 'c2', payload.decode('latin-1'))])
    buf = io.BytesIO(data)
    out = serialize.load(buf)
    assert len(out) == 1
    assert len(out[0][2]) == 256

  def test_unicode_fields_load_unchanged(self):
    # Some Python 2 writers emitted `unicode` instead of `str`.
    data = L.py2_list([L.py2_tuple([L.py2_unicode('wait'), L.py2_int(735)])])
    assert serialize.loads(data) == [('wait', 735)]

  def test_legacy_pickle_feeds_the_conversion_pipeline(self, ndr):
    """A legacy .ndr.pkl must still convert all the way to a score."""
    out = serialize.loads(L.ndr_to_py2_pickle(ndr))
    exprsco = rawsco_to_exprsco(ndf_to_rawsco(ndr_to_ndf(out)))
    assert exprsco[2].shape[1:] == (4, 3)
    assert exprsco[2].dtype == np.uint8


def test_security_caveat_is_documented():
  """The pickle risk must stay documented in the module users call."""
  doc = serialize.__doc__
  assert 'not a safe format' in doc
  assert 'arbitrary code' in doc
  assert 'trust' in doc
