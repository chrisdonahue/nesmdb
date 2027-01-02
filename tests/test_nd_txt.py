"""Text representation of NDR / NDF command lists."""

import pytest

import synth
from nesmdb.vgm import nd_to_txt, ndr_to_ndf, txt_to_nd, vgm_to_ndr


class TestNdrText:
  def test_round_trip(self, melody_vgm):
    ndr = vgm_to_ndr(melody_vgm)
    assert txt_to_nd(nd_to_txt(ndr)) == ndr

  def test_output_is_text_not_bytes(self, melody_vgm):
    txt = nd_to_txt(vgm_to_ndr(melody_vgm))
    assert isinstance(txt, str)
    # Regression: hexlify returns bytes on Python 3, which would have made
    # every register field render as "b'15'".
    assert "b'" not in txt

  def test_known_lines(self, melody_vgm):
    lines = nd_to_txt(vgm_to_ndr(melody_vgm)).split('\n')
    assert lines[0] == 'clock,1789773'
    assert 'apu,15,0f' in lines
    assert 'wait,735' in lines

  def test_one_command_per_line(self, melody_vgm):
    ndr = vgm_to_ndr(melody_vgm)
    assert len(nd_to_txt(ndr).split('\n')) == len(ndr)

  def test_ram_commands_are_dropped(self):
    nd = [('clock', 1789773), ('ram', 'c2', b'\x00\x01'), ('wait', 1)]
    assert nd_to_txt(nd) == 'clock,1789773\nwait,1'


class TestNdfText:
  def test_round_trip(self, melody_vgm):
    ndf = ndr_to_ndf(vgm_to_ndr(melody_vgm))
    assert txt_to_nd(nd_to_txt(ndf)) == ndf

  def test_six_fields_per_apu_command(self, melody_vgm):
    ndf = ndr_to_ndf(vgm_to_ndr(melody_vgm))
    for line in nd_to_txt(ndf).split('\n'):
      if line.startswith('apu,'):
        assert len(line.split(',')) == 6

  def test_known_line(self, melody_vgm):
    txt = nd_to_txt(ndr_to_ndf(vgm_to_ndr(melody_vgm)))
    assert 'apu,p1,vo,15,2,0' in txt.split('\n')


class TestParsing:
  def test_blank_lines_and_comments_are_skipped(self):
    txt = '\n'.join([
        '// a comment',
        '',
        'clock,1789773',
        '   ',
        '  wait,10  ',
        '// trailing comment',
    ])
    assert txt_to_nd(txt) == [('clock', 1789773), ('wait', 10)]

  def test_unknown_command_is_rejected(self):
    with pytest.raises(NotImplementedError, match='Invalid command'):
      txt_to_nd('bogus,1,2')

  def test_non_numeric_wait_is_rejected(self):
    with pytest.raises(ValueError):
      txt_to_nd('wait,abc')

  def test_short_apu_command_is_rejected(self):
    with pytest.raises(IndexError):
      txt_to_nd('apu,p1,vo,1,2')

  def test_empty_input_yields_empty_list(self):
    assert txt_to_nd('') == []
    assert txt_to_nd('\n\n') == []

  @pytest.mark.parametrize('newline', ['\n', '\r\n'])
  def test_line_endings(self, newline):
    txt = newline.join(['clock,1789773', 'wait,10'])
    assert txt_to_nd(txt) == [('clock', 1789773), ('wait', 10)]


def test_text_representation_survives_a_full_conversion(melody_vgm):
  from nesmdb.vgm import ndr_to_vgm
  ndr = txt_to_nd(nd_to_txt(vgm_to_ndr(melody_vgm)))
  assert vgm_to_ndr(ndr_to_vgm(ndr)) == ndr
