"""Binary parsing / serialization primitives and their type boundary."""

import struct

import pytest

from nesmdb.vgm import bintypes as bt


class TestTypeBoundary:
  """Each helper must return the documented type, not a Python 2 lookalike."""

  def test_b2h_returns_hex_text(self):
    out = bt.b2h(b'\xb4\x15')
    assert isinstance(out, str)
    assert out == 'b415'

  def test_b2h_accepts_bytearray_and_memoryview(self):
    assert bt.b2h(bytearray(b'\x0f')) == '0f'
    assert bt.b2h(memoryview(b'\x0f')) == '0f'

  def test_h2b_returns_bytes(self):
    assert bt.h2b('b415') == b'\xb4\x15'
    assert bt.h2b(b'b415') == b'\xb4\x15'

  def test_c2b_returns_one_byte(self):
    # Regression: Python 2's struct.pack('B', x)[0] was a one-character str,
    # but on Python 3 the same expression is an int. PR #11 fixed this one
    # correctly with a [0:1] slice; everything downstream depends on it.
    out = bt.c2b(0x66)
    assert isinstance(out, bytes)
    assert len(out) == 1
    assert out == b'\x66'

  def test_b2c_returns_int(self):
    # Regression: PR #11 changed this to `struct.unpack('B', x)[0:1]`, which
    # returns a *tuple*. Every arithmetic and comparison use then raised
    # TypeError, which is why ndr_to_ndf was broken in that PR.
    out = bt.b2c(b'\x0f')
    assert isinstance(out, int)
    assert out == 15

  @pytest.mark.parametrize('fn', [bt.b2lu, bt.b2bu, bt.b2lus, bt.b2bus])
  def test_unpackers_return_int_not_tuple(self, fn):
    width = 4 if fn in (bt.b2lu, bt.b2bu) else 2
    out = fn(b'\x01' * width)
    assert isinstance(out, int)
    assert not isinstance(out, tuple)

  def test_c2b_b2c_round_trip(self):
    for v in range(256):
      assert bt.b2c(bt.c2b(v)) == v


class TestEndianness:
  def test_four_byte_little_and_big(self):
    assert bt.b2lu(b'\x61\x01\x00\x00') == 0x161
    assert bt.b2bu(b'\x00\x00\x01\x61') == 0x161
    assert bt.i2lub(0x161) == b'\x61\x01\x00\x00'
    assert bt.i2bub(0x161) == b'\x00\x00\x01\x61'

  def test_two_byte_little_and_big(self):
    assert bt.b2lus(b'\xff\xff') == 65535
    assert bt.b2lus(b'\xdf\x02') == 735
    assert bt.b2bus(b'\x02\xdf') == 735
    assert bt.i2lusb(735) == b'\xdf\x02'
    assert bt.i2busb(735) == b'\x02\xdf'

  @pytest.mark.parametrize('v', [0, 1, 255, 256, 735, 65535, 0xffffffff])
  def test_int_byte_round_trips(self, v):
    if v <= 0xffff:
      assert bt.b2lus(bt.i2lusb(v)) == v
      assert bt.b2bus(bt.i2busb(v)) == v
    assert bt.b2lu(bt.i2lub(v)) == v
    assert bt.b2bu(bt.i2bub(v)) == v


class TestPointerArithmetic:
  def test_b2p_converts_little_endian_to_big_endian_hex(self):
    assert bt.b2p(struct.pack('<I', 0x8c)) == '0000008c'

  def test_offset_adds_and_stays_hex_text(self):
    out = bt.offset('0000008c', 0x34)
    assert isinstance(out, str)
    assert out == '000000c0'

  def test_read_slices_from_pointer(self):
    buf = bytes(range(16))
    assert bt.read(buf, '00000004') == buf[4:]

  def test_data_offset_chain_matches_nesmdb_layout(self):
    # 0x34 holds (0xc0 - 0x34); resolving it must land on 0xc0.
    field = struct.pack('<I', 0xc0 - 0x34)
    assert bt.offset(bt.b2p(field), 0x34) == '000000c0'


class TestRangeChecking:
  @pytest.mark.parametrize('bad', [-1, 256])
  def test_c2b_rejects_out_of_range(self, bad):
    with pytest.raises(struct.error):
      bt.c2b(bad)

  def test_i2lub_rejects_out_of_range(self):
    with pytest.raises(struct.error):
      bt.i2lub(0x1_0000_0000)

  @pytest.mark.parametrize('buf', [b'', b'\x01', b'\x01\x02\x03'])
  def test_b2lu_rejects_wrong_width(self, buf):
    with pytest.raises(struct.error):
      bt.b2lu(buf)

  def test_b2c_rejects_wrong_width(self):
    with pytest.raises(struct.error):
      bt.b2c(b'\x01\x02')


def test_public_surface_is_declared():
  # Star imports used to leak `binascii`/`struct` into the VGM modules.
  assert 'binascii' not in bt.__all__
  assert 'struct' not in bt.__all__
  for name in bt.__all__:
    assert callable(getattr(bt, name)), name
