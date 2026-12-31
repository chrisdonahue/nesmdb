"""The ``nesmdb_convert`` CLI: conversions, batch mode and error handling."""

import os
import subprocess
import sys

import numpy as np
import pytest

import synth
from nesmdb import serialize
from nesmdb.convert import main


@pytest.fixture
def workdir(tmp_path, melody_vgm):
  fp = tmp_path / 'song.vgm'
  fp.write_bytes(melody_vgm)
  return tmp_path, str(fp)


def run(args):
  """Invoke main() in-process and return its exit code."""
  return main([str(a) for a in args])


class TestSingleFileConversions:
  def test_vgm_to_ndr_writes_a_pickle(self, workdir):
    tmp, fp = workdir
    assert run(['vgm_to_ndr', fp]) == 0
    out = tmp / 'song.ndr.pkl'
    assert out.exists()
    with open(out, 'rb') as f:
      ndr = serialize.load(f)
    assert ndr[0][0] == 'clock'

  def test_the_documented_chain_vgm_ndr_txt_ndr_vgm(self, workdir):
    tmp, fp = workdir
    assert run(['vgm_to_ndr', fp]) == 0
    assert run(['ndr_to_txt', str(tmp / 'song.ndr.pkl')]) == 0
    txt = (tmp / 'song.ndr.txt').read_text()
    assert txt.startswith('clock,')
    assert run(['txt_to_ndr', str(tmp / 'song.ndr.txt')]) == 0
    assert run(['ndr_to_vgm', str(tmp / 'song.ndr.pkl')]) == 0
    assert (tmp / 'song.ndr.vgm').read_bytes()[:4] == b'Vgm '

  def test_vgm_to_ndf_and_back(self, workdir):
    tmp, fp = workdir
    assert run(['vgm_to_ndf', fp]) == 0
    assert run(['ndf_to_txt', str(tmp / 'song.ndf.pkl')]) == 0
    assert run(['txt_to_ndf', str(tmp / 'song.ndf.txt')]) == 0
    assert run(['ndf_to_vgm', str(tmp / 'song.ndf.pkl')]) == 0
    assert (tmp / 'song.ndf.vgm').read_bytes()[:4] == b'Vgm '

  def test_vgm_to_nlm_and_back(self, workdir):
    tmp, fp = workdir
    assert run(['vgm_to_nlm', fp]) == 0
    assert run(['nlm_to_vgm', str(tmp / 'song.nlm.pkl')]) == 0
    assert (tmp / 'song.nlm.vgm').read_bytes()[:4] == b'Vgm '

  def test_vgm_simplify_and_shorten(self, tmp_path, all_channel_vgm):
    fp = tmp_path / 'song.vgm'
    fp.write_bytes(all_channel_vgm)
    assert run(['vgm_simplify', str(fp)]) == 0
    simp = tmp_path / 'song.simp.vgm'
    assert len(simp.read_bytes()) < len(all_channel_vgm)
    # vgm_shorten parses the stream, so it must run on simplified input:
    # expansion-chip writes are only removed by vgm_simplify.
    shortenable = tmp_path / 'simple.vgm'
    shortenable.write_bytes(simp.read_bytes())
    assert run(['vgm_shorten', str(shortenable), '--vgm_shorten_nmax', '3']) == 0
    short = tmp_path / 'simple.short.vgm'
    assert short.exists()
    from nesmdb.vgm import vgm_to_ndr
    assert len(vgm_to_ndr(short.read_bytes())) == 4   # clock + 3 commands

  def test_score_conversions(self, tmp_path):
    vgm = synth.build_vgm(synth.score_melody_commands())
    fp = tmp_path / 'song.vgm'
    fp.write_bytes(vgm)
    assert run(['vgm_to_ndf', str(fp)]) == 0
    ndf = str(tmp_path / 'song.ndf.pkl')
    assert run(['ndf_to_exprsco', ndf, '--ndf_to_exprsco_rate', '24']) == 0
    expr = tmp_path / 'song.exprsco.pkl'
    with open(expr, 'rb') as f:
      rate, nsamps, score = serialize.load(f)
    assert rate == 24.
    assert score.shape[1:] == (4, 3)
    assert score.dtype == np.uint8

    assert run(['exprsco_to_seprsco', str(expr)]) == 0
    assert run(['exprsco_to_blndsco', str(expr)]) == 0
    assert (tmp_path / 'song.seprsco.pkl').exists()
    assert (tmp_path / 'song.blndsco.pkl').exists()

  def test_ndf_to_midi(self, tmp_path):
    pytest.importorskip('pretty_midi')
    vgm = synth.build_vgm(synth.score_melody_commands())
    fp = tmp_path / 'song.vgm'
    fp.write_bytes(vgm)
    assert run(['vgm_to_ndf', str(fp)]) == 0
    assert run(['ndf_to_midi', str(tmp_path / 'song.ndf.pkl')]) == 0
    assert (tmp_path / 'song.mid').read_bytes()[:4] == b'MThd'

  def test_default_exprsco_rate_no_longer_crashes(self, tmp_path):
    """Regression: omitting --ndf_to_exprsco_rate used to raise TypeError.

    The adaptive branch is reachable again; with too few note onsets it
    reports "Too few intervals" and the CLI returns a failure code instead
    of succeeding silently.
    """
    vgm = synth.build_vgm(synth.score_melody_commands())
    fp = tmp_path / 'song.vgm'
    fp.write_bytes(vgm)
    assert run(['vgm_to_ndf', str(fp)]) == 0
    code = run(['ndf_to_exprsco', str(tmp_path / 'song.ndf.pkl')])
    assert code == 1
    assert not (tmp_path / 'song.exprsco.pkl').exists()


class TestBatchMode:
  def test_batch_requires_an_output_directory(self, tmp_path, melody_vgm):
    a = tmp_path / 'a.vgm'
    b = tmp_path / 'b.vgm'
    a.write_bytes(melody_vgm)
    b.write_bytes(melody_vgm)
    assert run(['vgm_to_ndr', str(a), str(b)]) == 1

  def test_batch_writes_into_the_output_directory(self, tmp_path, melody_vgm):
    for name in ['a.vgm', 'b.vgm', 'c.vgm']:
      (tmp_path / name).write_bytes(melody_vgm)
    out = tmp_path / 'out'
    assert run(['vgm_to_ndr', *[str(tmp_path / n) for n in
                                ['a.vgm', 'b.vgm', 'c.vgm']],
                '--out_dir', str(out)]) == 0
    assert sorted(os.listdir(out)) == ['a.ndr.pkl', 'b.ndr.pkl', 'c.ndr.pkl']

  def test_a_bad_file_does_not_abort_the_batch(self, tmp_path, melody_vgm,
                                               capsys):
    (tmp_path / 'good.vgm').write_bytes(melody_vgm)
    (tmp_path / 'bad.vgm').write_bytes(b'not a vgm at all')
    out = tmp_path / 'out'
    code = run(['vgm_to_ndr', str(tmp_path / 'bad.vgm'),
                str(tmp_path / 'good.vgm'), '--out_dir', str(out)])
    assert code == 1                       # at least one failure
    assert (out / 'good.ndr.pkl').exists()  # ...but the good one converted
    assert not (out / 'bad.ndr.pkl').exists()

  def test_existing_output_directory_warns_but_proceeds(self, tmp_path,
                                                        melody_vgm, capsys):
    (tmp_path / 'a.vgm').write_bytes(melody_vgm)
    out = tmp_path / 'out'
    out.mkdir()
    assert run(['vgm_to_ndr', str(tmp_path / 'a.vgm'), '--out_dir',
                str(out)]) == 0
    assert 'already exists' in capsys.readouterr().err


class TestErrorHandling:
  def test_unknown_conversion_exits_with_usage_error(self):
    with pytest.raises(SystemExit) as excinfo:
      run(['not_a_conversion', 'x.vgm'])
    assert excinfo.value.code == 2

  def test_missing_arguments_exit_with_usage_error(self):
    with pytest.raises(SystemExit) as excinfo:
      run(['vgm_to_ndr'])
    assert excinfo.value.code == 2

  def test_wrong_input_extension_is_rejected(self, tmp_path, melody_vgm,
                                             capsys):
    fp = tmp_path / 'song.bin'
    fp.write_bytes(melody_vgm)
    assert run(['vgm_to_ndr', str(fp)]) == 1
    assert 'Expected .vgm filetype' in capsys.readouterr().err

  def test_skip_verify_bypasses_the_extension_check(self, tmp_path,
                                                    melody_vgm):
    fp = tmp_path / 'song.bin'
    fp.write_bytes(melody_vgm)
    assert run(['vgm_to_ndr', str(fp), '--skip_verify']) == 0

  def test_missing_input_file_raises(self, tmp_path):
    with pytest.raises(FileNotFoundError):
      run(['vgm_to_ndr', str(tmp_path / 'nope.vgm')])

  def test_corrupt_input_is_reported_not_crashed(self, tmp_path, capsys):
    fp = tmp_path / 'song.vgm'
    fp.write_bytes(b'\x00' * 300)
    assert run(['vgm_to_ndr', str(fp)]) == 1
    err = capsys.readouterr().err
    assert 'song.vgm' in err
    assert 'Traceback' in err

  def test_rendering_without_a_renderer_is_reported(self, tmp_path, melody_vgm,
                                                    monkeypatch, capsys,
                                                    renderer_reset):
    from nesmdb import renderer
    for var in renderer.ENV_VARS:
      monkeypatch.delenv(var, raising=False)
    renderer.set_renderer(None)
    monkeypatch.setenv('PATH', '')
    fp = tmp_path / 'song.vgm'
    fp.write_bytes(melody_vgm)
    assert run(['vgm_to_wav', str(fp)]) == 1
    assert 'RendererNotFound' in capsys.readouterr().err


class TestEntryPoint:
  def test_console_script_is_importable_as_a_module(self):
    out = subprocess.run(
        [sys.executable, '-m', 'nesmdb.convert', '--help'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert out.returncode == 0, out.stderr
    assert 'nesmdb_convert' in out.stdout

  def test_help_lists_every_conversion(self):
    out = subprocess.run(
        [sys.executable, '-m', 'nesmdb.convert', '--help'],
        stdout=subprocess.PIPE, text=True)
    for conversion in ['vgm_to_ndr', 'ndf_to_midi', 'seprsco_to_wav',
                       'vgm_simplify', 'blndsco_to_wav']:
      assert conversion in out.stdout

  def test_cycle_module_requires_a_score_rate(self):
    out = subprocess.run(
        [sys.executable, '-m', 'nesmdb.cycle', 'exprsco', 'x.vgm'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert out.returncode == 1
    assert 'Must specify --score_rate' in out.stderr
