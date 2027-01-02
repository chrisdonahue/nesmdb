"""VGM <-> NDR: register fidelity, command ordering, waits, malformed input."""

import struct

import pytest

import synth
from nesmdb.vgm import ndr_to_vgm, vgm_to_ndr

# The NDR that tests/synth.simple_melody_commands() must produce, written out
# by hand from the fixture definition rather than captured from the library.
# Note the 16-sample short wait and the 882-sample PAL wait collapse to 898.
EXPECTED_MELODY_NDR = [
    ('clock', synth.NTSC_CLOCK),
    ('apu', '17', '40'),
    ('apu', '15', '0f'),
    ('apu', '00', 'bf'),
    ('apu', '01', '08'),
    ('apu', '02', 'fd'),
    ('apu', '03', '08'),
    ('wait', 735),
    ('apu', '02', '9f'),
    ('apu', '03', '09'),
    ('wait', 2000),
    ('apu', '02', '7e'),
    ('apu', '03', '0a'),
    ('wait', 898),
    ('apu', '15', '00'),
    ('wait', 1),
]
EXPECTED_MELODY_NSAMPS = 735 + 2000 + 16 + 882 + 1


class TestParse:
  def test_exact_command_stream(self, melody_vgm):
    assert vgm_to_ndr(melody_vgm) == EXPECTED_MELODY_NDR

  def test_register_values_are_hex_text(self, melody_vgm):
    for comm in vgm_to_ndr(melody_vgm):
      if comm[0] == 'apu':
        assert isinstance(comm[1], str) and isinstance(comm[2], str)
        assert len(comm[1]) == 2 and len(comm[2]) == 2
        assert comm[1] == comm[1].lower() and comm[2] == comm[2].lower()

  def test_total_sample_count_is_preserved(self, melody_vgm):
    ndr = vgm_to_ndr(melody_vgm)
    assert sum(c[1] for c in ndr if c[0] == 'wait') == EXPECTED_MELODY_NSAMPS

  def test_clock_is_first_command(self, melody_vgm):
    assert vgm_to_ndr(melody_vgm)[0] == ('clock', synth.NTSC_CLOCK)

  @pytest.mark.parametrize('clock', [synth.NTSC_CLOCK,
                                     synth.NTSC_CLOCK_ALT,
                                     synth.PAL_CLOCK])
  def test_supported_clock_rates(self, clock):
    vgm = synth.build_vgm([synth.apu(0x15, 0x0f), synth.wait(100)], clock=clock)
    assert vgm_to_ndr(vgm)[0] == ('clock', clock)

  @pytest.mark.parametrize('flag,message', [
      (0x80000000, 'Famicon Disk System'),
      (0x40000000, 'Multiple NES APUs'),
  ])
  def test_clock_flag_bits_are_rejected(self, flag, message):
    vgm = synth.build_vgm([synth.wait(100)], clock=synth.NTSC_CLOCK | flag)
    with pytest.raises(Exception, match=message):
      vgm_to_ndr(vgm)

  def test_unsupported_clock_rate_is_rejected(self):
    vgm = synth.build_vgm([synth.wait(100)], clock=1000000)
    with pytest.raises(Exception, match='Invalid NES APU Clock rate 1000000'):
      vgm_to_ndr(vgm)

  def test_data_block_is_captured_as_binary(self):
    payload = bytes(range(32))
    vgm = synth.build_vgm([synth.data_block(payload), synth.wait(10)])
    ndr = vgm_to_ndr(vgm)
    ram = [c for c in ndr if c[0] == 'ram']
    assert len(ram) == 1
    assert ram[0][1] == 'c2'
    assert ram[0][2] == payload
    assert isinstance(ram[0][2], bytes)


class TestWaitCommands:
  @pytest.mark.parametrize('n', [1, 2, 8, 16])
  def test_short_wait_is_n_samples(self, n):
    vgm = synth.build_vgm([synth.wait_short(n)])
    assert vgm_to_ndr(vgm) == [('clock', synth.NTSC_CLOCK), ('wait', n)]

  def test_every_short_wait_opcode(self):
    # 0x70..0x7f must decode to 1..16 samples, and the opcode nibble must not
    # be confused with the command nibble.
    for i in range(16):
      vgm = synth.build_vgm([bytes([0x70 | i])])
      assert vgm_to_ndr(vgm)[1] == ('wait', i + 1)

  @pytest.mark.parametrize('n', [0, 1, 735, 882, 4410, 65534, 65535])
  def test_long_wait_round_trips(self, n):
    vgm = synth.build_vgm([synth.wait(n)])
    assert vgm_to_ndr(vgm)[1:] == [('wait', n)]

  def test_frame_waits(self):
    vgm = synth.build_vgm([synth.wait_ntsc_frame()])
    assert vgm_to_ndr(vgm)[1] == ('wait', 735)
    vgm = synth.build_vgm([synth.wait_pal_frame()])
    assert vgm_to_ndr(vgm)[1] == ('wait', 882)

  def test_adjacent_waits_are_collapsed(self):
    vgm = synth.build_vgm([synth.wait(10), synth.wait_short(5),
                           synth.wait_ntsc_frame(), synth.wait(20)])
    assert vgm_to_ndr(vgm)[1:] == [('wait', 10 + 5 + 735 + 20)]

  def test_waits_separated_by_writes_are_not_collapsed(self):
    vgm = synth.build_vgm([synth.wait(10), synth.apu(0x15, 0x01),
                           synth.wait(20)])
    assert vgm_to_ndr(vgm)[1:] == [
        ('wait', 10), ('apu', '15', '01'), ('wait', 20)]

  def test_commands_after_halt_are_ignored(self):
    data = synth.wait(10) + b'\x66' + synth.apu(0x15, 0x0f)
    # total_nsamps must still describe only the pre-halt stream
    vgm = synth.build_vgm([data], terminate=False, total_nsamps=10)
    assert vgm_to_ndr(vgm)[1:] == [('wait', 10)]


class TestSerialize:
  def test_header_integrity(self):
    vgm = ndr_to_vgm(EXPECTED_MELODY_NDR)
    assert vgm[0x00:0x04] == b'Vgm '
    assert struct.unpack('<I', vgm[0x04:0x08])[0] == len(vgm) - 0x04
    assert struct.unpack('<I', vgm[0x08:0x0c])[0] == 0x161
    assert struct.unpack('<I', vgm[0x18:0x1c])[0] == EXPECTED_MELODY_NSAMPS
    assert struct.unpack('<I', vgm[0x24:0x28])[0] == 0
    assert struct.unpack('<I', vgm[0x34:0x38])[0] == 0xc0 - 0x34
    assert struct.unpack('<I', vgm[0x84:0x88])[0] == synth.NTSC_CLOCK
    assert vgm[-1:] == b'\x66'

  def test_header_is_192_bytes_of_which_only_known_fields_are_set(self):
    vgm = ndr_to_vgm([('clock', synth.NTSC_CLOCK)])
    assert len(vgm) == 0xc0 + 1  # header + halt
    nonzero = {i for i, b in enumerate(vgm[:0xc0]) if b}
    assert nonzero <= set(range(0x00, 0x04)) | set(range(0x04, 0x08)) | \
        set(range(0x08, 0x0c)) | set(range(0x18, 0x1c)) | \
        set(range(0x34, 0x38)) | set(range(0x84, 0x88))

  def test_returns_bytes(self):
    assert isinstance(ndr_to_vgm([('clock', synth.NTSC_CLOCK)]), bytes)

  def test_apu_writes_are_emitted_verbatim(self):
    ndr = [('clock', synth.NTSC_CLOCK), ('apu', '0a', 'ff'), ('apu', '15', '1f')]
    vgm = ndr_to_vgm(ndr)
    assert vgm[0xc0:] == b'\xb4\x0a\xff\xb4\x15\x1f\x66'

  def test_wait_longer_than_65535_is_split(self):
    ndr = [('clock', synth.NTSC_CLOCK), ('wait', 65535 * 2 + 7)]
    vgm = ndr_to_vgm(ndr)
    assert struct.unpack('<I', vgm[0x18:0x1c])[0] == 65535 * 2 + 7
    assert vgm[0xc0:] == (b'\x61\xff\xff' * 2) + b'\x61\x07\x00' + b'\x66'
    assert vgm_to_ndr(vgm)[1:] == [('wait', 65535 * 2 + 7)]

  def test_ram_commands_are_not_serializable(self):
    ndr = [('clock', synth.NTSC_CLOCK), ('ram', 'c2', b'\x00')]
    with pytest.raises(NotImplementedError):
      ndr_to_vgm(ndr)

  def test_unknown_command_is_rejected(self):
    with pytest.raises(NotImplementedError):
      ndr_to_vgm([('clock', synth.NTSC_CLOCK), ('bogus', 1)])

  def test_missing_clock_is_rejected(self):
    with pytest.raises(AssertionError):
      ndr_to_vgm([('wait', 1)])


class TestRoundTrip:
  @pytest.mark.parametrize('fixture', ['melody_vgm', 'all_channel_plain_vgm'])
  def test_ndr_survives_a_vgm_round_trip(self, fixture, request):
    vgm = request.getfixturevalue(fixture)
    ndr = vgm_to_ndr(vgm)
    assert vgm_to_ndr(ndr_to_vgm(ndr)) == ndr

  def test_serialize_is_deterministic(self, melody_vgm):
    ndr = vgm_to_ndr(melody_vgm)
    assert ndr_to_vgm(ndr) == ndr_to_vgm(ndr)

  def test_round_trip_preserves_register_sequence(self, all_channel_plain_vgm):
    ndr = vgm_to_ndr(all_channel_plain_vgm)
    writes = [c for c in ndr if c[0] == 'apu']
    again = [c for c in vgm_to_ndr(ndr_to_vgm(ndr)) if c[0] == 'apu']
    assert writes == again


class TestMalformedInput:
  def test_truncated_header(self):
    with pytest.raises(ValueError, match='too short'):
      vgm_to_ndr(b'Vgm ' + b'\x00' * 16)

  def test_empty_input(self):
    with pytest.raises(ValueError, match='too short'):
      vgm_to_ndr(b'')

  def test_wrong_eof_offset(self, melody_vgm):
    bad = bytearray(melody_vgm)
    bad[0x04:0x08] = struct.pack('<I', 0x1234)
    with pytest.raises(Exception, match='EOF offset does not match file size'):
      vgm_to_ndr(bytes(bad))

  @pytest.mark.parametrize('version', [0x150, 0x160, 0x170, 0x171])
  def test_unsupported_version(self, version):
    vgm = synth.build_vgm([synth.wait(1)], version=version)
    with pytest.raises(NotImplementedError, match='Invalid version'):
      vgm_to_ndr(vgm)

  def test_nonzero_global_rate(self):
    vgm = synth.build_vgm([synth.wait(1)], global_rate=60)
    with pytest.raises(NotImplementedError, match='Global rate is 60'):
      vgm_to_ndr(vgm)

  def test_unknown_command_byte(self):
    vgm = synth.build_vgm([b'\x4f'], terminate=False, total_nsamps=0)
    with pytest.raises(NotImplementedError, match='4f'):
      vgm_to_ndr(vgm)

  def test_truncated_long_wait(self):
    vgm = synth.build_vgm([b'\x61\x01'], terminate=False, total_nsamps=0)
    with pytest.raises(ValueError, match='Truncated VGM data'):
      vgm_to_ndr(vgm)

  def test_truncated_apu_write(self):
    vgm = synth.build_vgm([b'\xb4\x15'], terminate=False, total_nsamps=0)
    with pytest.raises(ValueError, match='Truncated VGM data'):
      vgm_to_ndr(vgm)

  def test_truncated_data_block_payload(self):
    bad = b'\x67\x66\xc2' + struct.pack('<I', 999) + b'\x01\x02'
    vgm = synth.build_vgm([bad], terminate=False, total_nsamps=0)
    with pytest.raises(ValueError, match='Truncated VGM data'):
      vgm_to_ndr(vgm)

  def test_data_block_with_wrong_marker(self):
    bad = b'\x67\x00\xc2' + struct.pack('<I', 0)
    vgm = synth.build_vgm([bad], terminate=False, total_nsamps=0)
    with pytest.raises(ValueError, match='Malformed data block'):
      vgm_to_ndr(vgm)

  def test_unsupported_data_block_type(self):
    vgm = synth.build_vgm([synth.data_block(b'', block_type=0x00)],
                          total_nsamps=0)
    with pytest.raises(NotImplementedError):
      vgm_to_ndr(vgm)

  def test_sample_count_mismatch(self, melody_vgm):
    bad = bytearray(melody_vgm)
    bad[0x18:0x1c] = struct.pack('<I', EXPECTED_MELODY_NSAMPS + 1)
    with pytest.raises(AssertionError):
      vgm_to_ndr(bytes(bad))
