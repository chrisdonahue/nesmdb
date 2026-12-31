"""Renderer discovery, configuration and failure handling."""

import os
import stat
import subprocess
import sys

import numpy as np
import pytest

import synth
from nesmdb import renderer
from nesmdb.renderer import RendererNotFound
from nesmdb.vgm import load_vgmwav, save_vgmwav, vgm_to_wav


def make_fake_renderer(path, exit_code=0, write_wav=True, body=None):
  """Write an executable stub that mimics vgm2wav's command line."""
  if body is None:
    body = (
        'import sys\n'
        'args = sys.argv[1:]\n'
        'assert args[0] == "--loop-count" and args[1] == "1", args\n'
        'vgm_fp, wav_fp = args[2], args[3]\n'
        'assert open(vgm_fp, "rb").read()[:4] == b"Vgm "\n'
        + ('import wave, struct\n'
           'w = wave.open(wav_fp, "wb")\n'
           'w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)\n'
           'w.writeframes(struct.pack("<100h", *([1000] * 100)))\n'
           'w.close()\n' if write_wav else '')
        + 'sys.exit({})\n'.format(exit_code))
  with open(path, 'w') as f:
    f.write('#!{}\n'.format(sys.executable))
    f.write(body)
  os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC | stat.S_IXGRP)
  return path


@pytest.fixture
def clean_env(monkeypatch, renderer_reset):
  """No renderer configured anywhere, and nothing named vgm2wav on $PATH."""
  for var in renderer.ENV_VARS:
    monkeypatch.delenv(var, raising=False)
  renderer.set_renderer(None)
  monkeypatch.setenv('PATH', '')
  return renderer


@pytest.fixture
def fake_renderer(tmp_path):
  return make_fake_renderer(str(tmp_path / 'vgm2wav'))


class TestImportIsAlwaysPossible:
  def test_importing_nesmdb_does_not_need_a_renderer(self, clean_env):
    """A missing renderer must never break import or non-rendering work."""
    code = (
        'import os, sys; os.environ.pop("VGMTOWAV", None); '
        'os.environ.pop("NESMDB_VGM2WAV", None); os.environ["PATH"] = ""; '
        'import nesmdb, nesmdb.vgm, nesmdb.score, nesmdb.convert, nesmdb.cycle; '
        'print(nesmdb.__version__)')
    out = subprocess.run([sys.executable, '-c', code], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip()

  def test_conversions_work_without_a_renderer(self, clean_env, melody_vgm):
    from nesmdb.vgm import ndr_to_vgm, vgm_to_ndr
    ndr = vgm_to_ndr(melody_vgm)
    assert vgm_to_ndr(ndr_to_vgm(ndr)) == ndr

  def test_rendering_raises_a_clear_error(self, clean_env, melody_vgm):
    with pytest.raises(RendererNotFound) as excinfo:
      vgm_to_wav(melody_vgm)
    message = str(excinfo.value)
    assert 'vgm2wav' in message
    assert 'NESMDB_VGM2WAV' in message
    assert 'build_vgm2wav.py' in message


class TestDiscoveryOrder:
  def test_explicit_argument_wins(self, clean_env, tmp_path, melody_vgm):
    chosen = make_fake_renderer(str(tmp_path / 'chosen'))
    other = make_fake_renderer(str(tmp_path / 'other'))
    renderer.set_renderer(other)
    assert renderer.find_renderer(chosen) == chosen

  def test_set_renderer_beats_the_environment(self, clean_env, tmp_path,
                                              monkeypatch):
    configured = make_fake_renderer(str(tmp_path / 'configured'))
    env_one = make_fake_renderer(str(tmp_path / 'from_env'))
    monkeypatch.setenv('NESMDB_VGM2WAV', env_one)
    renderer.set_renderer(configured)
    assert renderer.find_renderer() == configured

  def test_nesmdb_env_var_beats_legacy_var(self, clean_env, tmp_path,
                                           monkeypatch):
    new = make_fake_renderer(str(tmp_path / 'new'))
    legacy = make_fake_renderer(str(tmp_path / 'legacy'))
    monkeypatch.setenv('NESMDB_VGM2WAV', new)
    monkeypatch.setenv('VGMTOWAV', legacy)
    assert renderer.find_renderer() == new

  def test_legacy_vgmtowav_is_honoured(self, clean_env, tmp_path, monkeypatch):
    legacy = make_fake_renderer(str(tmp_path / 'legacy'))
    monkeypatch.setenv('VGMTOWAV', legacy)
    assert renderer.find_renderer() == legacy

  def test_path_lookup_is_reachable(self, clean_env, tmp_path, monkeypatch):
    """Regression: upstream always set a package-relative candidate first,
    so the $PATH branch was dead code."""
    on_path = make_fake_renderer(str(tmp_path / 'vgm2wav'))
    monkeypatch.setenv('PATH', str(tmp_path))
    assert renderer.find_renderer() == on_path

  def test_clearing_the_override(self, clean_env, tmp_path):
    configured = make_fake_renderer(str(tmp_path / 'configured'))
    renderer.set_renderer(configured)
    assert renderer.get_renderer() == configured
    renderer.set_renderer(None)
    assert renderer.get_renderer() is None
    with pytest.raises(RendererNotFound):
      renderer.find_renderer()


class TestMisconfiguration:
  def test_missing_file_in_env_var_is_reported(self, clean_env, monkeypatch,
                                               tmp_path):
    monkeypatch.setenv('NESMDB_VGM2WAV', str(tmp_path / 'nope'))
    with pytest.raises(RendererNotFound, match='does not exist'):
      renderer.find_renderer()

  def test_non_executable_file_in_env_var_is_reported(self, clean_env,
                                                      monkeypatch, tmp_path):
    plain = tmp_path / 'plain'
    plain.write_text('not executable')
    os.chmod(str(plain), 0o644)
    monkeypatch.setenv('VGMTOWAV', str(plain))
    with pytest.raises(RendererNotFound, match='not executable'):
      renderer.find_renderer()

  def test_set_renderer_validates_immediately(self, clean_env, tmp_path):
    with pytest.raises(RendererNotFound, match='does not exist'):
      renderer.set_renderer(str(tmp_path / 'nope'))
    assert renderer.get_renderer() is None

  def test_explicit_argument_is_validated(self, clean_env, tmp_path, melody_vgm):
    with pytest.raises(RendererNotFound, match='does not exist'):
      vgm_to_wav(melody_vgm, renderer=str(tmp_path / 'nope'))

  def test_misconfiguration_does_not_silently_fall_through(
      self, clean_env, tmp_path, monkeypatch):
    """A typo in $VGMTOWAV must be reported, not papered over with $PATH."""
    good = make_fake_renderer(str(tmp_path / 'vgm2wav'))
    monkeypatch.setenv('PATH', str(tmp_path))
    monkeypatch.setenv('VGMTOWAV', str(tmp_path / 'typo'))
    with pytest.raises(RendererNotFound, match='does not exist'):
      renderer.find_renderer()


class TestRendererFailure:
  def test_nonzero_exit_is_reported(self, clean_env, tmp_path, melody_vgm):
    bad = make_fake_renderer(str(tmp_path / 'vgm2wav'), exit_code=3,
                             write_wav=False)
    with pytest.raises(RuntimeError, match='Invalid return code 3'):
      vgm_to_wav(melody_vgm, renderer=bad)

  def test_silent_success_without_output_is_reported(self, clean_env, tmp_path,
                                                     melody_vgm):
    bad = make_fake_renderer(str(tmp_path / 'vgm2wav'), write_wav=False)
    with pytest.raises(RuntimeError, match='wrote no output'):
      vgm_to_wav(melody_vgm, renderer=bad)

  def test_stderr_is_surfaced(self, clean_env, tmp_path, melody_vgm):
    bad = make_fake_renderer(
        str(tmp_path / 'vgm2wav'),
        body='import sys\nprint("boom: bad vgm", file=sys.stderr)\n'
             'sys.exit(1)\n')
    with pytest.raises(RuntimeError, match='boom: bad vgm'):
      vgm_to_wav(melody_vgm, renderer=bad)

  def test_paths_with_spaces_are_passed_intact(self, clean_env, tmp_path,
                                               melody_vgm):
    """Regression: the command used to be built by splitting a format string."""
    spaced = tmp_path / 'dir with spaces'
    spaced.mkdir()
    binary = make_fake_renderer(str(spaced / 'vgm2wav'))
    wav = vgm_to_wav(melody_vgm, renderer=binary)
    assert wav.shape == (100,)


class TestStubbedRendering:
  def test_output_is_mono_float32(self, clean_env, fake_renderer, melody_vgm):
    wav = vgm_to_wav(melody_vgm, renderer=fake_renderer)
    assert wav.dtype == np.float32
    assert wav.ndim == 1
    assert np.all(np.abs(wav) <= 1.0)

  def test_temporary_files_are_cleaned_up(self, clean_env, fake_renderer,
                                          melody_vgm, tmp_path):
    import glob
    import tempfile
    before = set(glob.glob(os.path.join(tempfile.gettempdir(), 'nesmdb-*')))
    vgm_to_wav(melody_vgm, renderer=fake_renderer)
    after = set(glob.glob(os.path.join(tempfile.gettempdir(), 'nesmdb-*')))
    assert after <= before


class TestWavHelpers:
  def test_save_then_load_round_trip(self, tmp_path):
    wav = np.linspace(-0.5, 0.5, 1000).astype(np.float32)
    fp = str(tmp_path / 'a.wav')
    save_vgmwav(fp, wav)
    out = load_vgmwav(fp)
    assert out.dtype == np.float32
    assert out.shape == wav.shape
    assert np.allclose(out, wav, atol=1e-4)

  def test_save_does_not_mutate_its_input(self, tmp_path):
    """Regression: save_vgmwav used to scale the caller's array in place."""
    wav = np.linspace(-0.5, 0.5, 100).astype(np.float32)
    before = wav.copy()
    save_vgmwav(str(tmp_path / 'a.wav'), wav)
    assert np.array_equal(wav, before)

  def test_stereo_input_is_downmixed_to_the_left_channel(self, tmp_path):
    from scipy.io.wavfile import write as wavwrite
    stereo = np.zeros((50, 2), dtype=np.int16)
    stereo[:, 0] = 16384
    stereo[:, 1] = -16384
    fp = str(tmp_path / 's.wav')
    wavwrite(fp, 44100, stereo)
    out = load_vgmwav(fp)
    assert out.shape == (50,)
    assert np.all(out > 0)

  def test_wrong_sample_rate_is_rejected(self, tmp_path):
    from scipy.io.wavfile import write as wavwrite
    fp = str(tmp_path / 'r.wav')
    wavwrite(fp, 22050, np.zeros(10, dtype=np.int16))
    with pytest.raises(AssertionError):
      load_vgmwav(fp)


def test_describe_discovery_never_raises(clean_env):
  text = renderer.describe_discovery()
  assert 'vgm2wav discovery' in text
  assert 'unresolved' in text
