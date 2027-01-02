"""Tests for the source patches applied by ``scripts/build_vgm2wav.py``.

The VGMPlay sources are not vendored, so each test builds a minimal stand-in
tree containing only the lines the patches anchor on, laid out as in the
pinned 0.40.8 release (including its CRLF line endings in the C files). The
macOS patch set is exercised on every host via ``is_macos=True``.

Skipped when ``scripts/`` is absent, e.g. when the suite is run against an
installed wheel from outside a source checkout.
"""

import importlib.util
import io
import os
import pathlib
import shutil
import subprocess

import pytest

_SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))), 'scripts', 'build_vgm2wav.py')

pytestmark = pytest.mark.skipif(
    not os.path.isfile(_SCRIPT), reason='scripts/build_vgm2wav.py not present')


@pytest.fixture(scope='module')
def build_script():
  spec = importlib.util.spec_from_file_location('build_vgm2wav', _SCRIPT)
  mod = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(mod)
  return mod


# Structure of the 0.40.8 Makefile around the switches the script edits.
_MAKEFILE = """\
# Uncomment if you build on Mac OSX
#MACOSX = 1

# Uncomment if you want to use libao instead of OSS for sound streaming under Linux
USE_LIBAO = 1

ifdef MACOSX
ifndef USE_LIBAO
# Mac OSX requires libAO
USE_LIBAO = 1
endif
endif

ifdef USE_LIBAO
MAINFLAGS += -DUSE_LIBAO
endif

print-vars:
\t@echo "MACOSX=[$(MACOSX)] USE_LIBAO=[$(USE_LIBAO)] MAINFLAGS=[$(MAINFLAGS)]"
"""

_STREAM_C = (
    '#ifdef __NetBSD__\r\n'
    '#include <sys/audioio.h>\r\n'
    '#elif defined(__APPLE__)\r\n'
    '// nothing\r\n'
    '#else\r\n'
    '#include <linux/soundcard.h>\r\n'
    '#endif\r\n')

_VGMPLAY_C = (
    '#ifdef __MACH__\r\n'
    'int clock_gettime(int clk_id, struct timespec *t)\r\n'
    '{\r\n'
    '\treturn 0;\r\n'
    '}\r\n')

_ADDFMTS_C = 'UINT32 VGMMaxLoop;\r\nbool VGMEnd;\r\nbool EndPlay;\r\n'


@pytest.fixture
def src_tree(tmp_path):
  files = {
      'Makefile': _MAKEFILE,
      'Stream.c': _STREAM_C,
      'VGMPlay.c': _VGMPLAY_C,
      'VGMPlay_AddFmts.c': _ADDFMTS_C,
  }
  for name, text in files.items():
    with open(tmp_path / name, 'w', newline='') as f:
      f.write(text)
  return tmp_path


def _read(path):
  with open(path) as f:
    return f.read()


def _make_vars(src_dir):
  make = shutil.which('make')
  if make is None:
    pytest.skip('make not available')
  out = subprocess.run([make, '-s', '-C', str(src_dir), 'print-vars'],
                       check=True, stdout=subprocess.PIPE, text=True)
  return out.stdout.strip()


class TestMacosPatches:
  def test_libao_is_not_forced_back_on(self, build_script, src_tree):
    build_script.prepare_source(str(src_tree), False, is_macos=True)
    # Regression: MACOSX=1 used to re-enable USE_LIBAO, so Stream.c included
    # <ao/ao.h>, which does not exist on a stock Mac.
    assert _make_vars(src_tree) == 'MACOSX=[1] USE_LIBAO=[] MAINFLAGS=[]'

  def test_unpatched_makefile_forces_libao(self, src_tree):
    """Documents the defect the patch removes."""
    with open(src_tree / 'Makefile', 'w') as f:
      f.write(_MAKEFILE.replace('#MACOSX = 1', 'MACOSX = 1')
              .replace('\nUSE_LIBAO = 1\n\nifdef', '\n#USE_LIBAO = 1\n\nifdef'))
    assert 'USE_LIBAO=[1]' in _make_vars(src_tree)

  def test_stream_c_includes_the_oss_shim(self, build_script, src_tree):
    build_script.prepare_source(str(src_tree), False, is_macos=True)
    stream = _read(src_tree / 'Stream.c')
    assert ('#elif defined(__APPLE__)\n#include "{}"'.format(
        build_script.MACOS_OSS_SHIM_NAME)) in stream
    assert '#include <linux/soundcard.h>' in stream   # Linux path untouched

  def test_oss_shim_defines_what_stream_c_uses(self, build_script, src_tree):
    build_script.prepare_source(str(src_tree), False, is_macos=True)
    shim = _read(src_tree / build_script.MACOS_OSS_SHIM_NAME)
    for name in ('SNDCTL_DSP_SETFRAGMENT', 'SNDCTL_DSP_SETFMT',
                 'SNDCTL_DSP_CHANNELS', 'SNDCTL_DSP_SPEED', 'AFMT_S16_NE'):
      assert '#define {} '.format(name) in shim

  def test_clock_gettime_shim_is_renamed(self, build_script, src_tree):
    build_script.prepare_source(str(src_tree), False, is_macos=True)
    text = _read(src_tree / 'VGMPlay.c')
    assert 'int unused_clock_gettime(' in text
    assert 'int clock_gettime(' not in text

  def test_vgmend_patch_still_applies(self, build_script, src_tree):
    build_script.prepare_source(str(src_tree), False, is_macos=True)
    assert '\nextern bool VGMEnd;\n' in _read(src_tree / 'VGMPlay_AddFmts.c')

  @pytest.mark.parametrize('name, anchor', [
      ('Makefile', '# Mac OSX requires libAO\nUSE_LIBAO = 1'),
      ('Stream.c', '// nothing'),
      ('VGMPlay.c', 'int clock_gettime'),
  ])
  def test_missing_anchor_is_an_error(self, build_script, src_tree, name,
                                      anchor):
    """The source is hash-pinned; a patch that no longer applies must fail
    loudly rather than be skipped."""
    path = src_tree / name
    text = _read(path).replace(anchor, 'something else')
    with open(path, 'w') as f:
      f.write(text)
    with pytest.raises(RuntimeError, match='Expected to find'):
      build_script.prepare_source(str(src_tree), False, is_macos=True)


class TestOtherPlatformsUnchanged:
  def test_linux_patch_set(self, build_script, src_tree):
    build_script.prepare_source(str(src_tree), False, is_macos=False)
    assert _make_vars(src_tree) == 'MACOSX=[] USE_LIBAO=[] MAINFLAGS=[]'
    assert _read(src_tree / 'Stream.c') == _STREAM_C.replace('\r\n', '\n')
    assert 'int clock_gettime(' in _read(src_tree / 'VGMPlay.c')
    assert not os.path.exists(src_tree / build_script.MACOS_OSS_SHIM_NAME)
    assert '\nextern bool VGMEnd;\n' in _read(src_tree / 'VGMPlay_AddFmts.c')


class TestWindowsBuild:
  """The MinGW-w64 build, exercised on every host with the tools faked."""

  @pytest.fixture
  def tools(self, build_script, monkeypatch):
    present = {'make', 'gcc', 'sh', 'mkdir'}
    monkeypatch.setattr(build_script.shutil, 'which',
                        lambda name: name if name in present else None)
    return present

  def _run_build(self, build_script, monkeypatch, src, is_windows):
    seen = {}

    class Done:
      returncode = 0

    def fake_run(cmd, env):
      seen.update(cmd=cmd, env=env)
      (src / build_script.executable_name(is_windows)).write_bytes(b'')
      return Done

    monkeypatch.setattr(build_script.subprocess, 'run', fake_run)
    monkeypatch.delenv('LDFLAGS', raising=False)
    monkeypatch.delenv('CFLAGS', raising=False)
    binary = build_script.build(str(src), None, False, is_windows=is_windows)
    return seen['cmd'], seen['env'], os.path.basename(binary)

  def test_uses_the_makefiles_own_windows_switch(
      self, build_script, tools, tmp_path, monkeypatch):
    cmd, env, name = self._run_build(build_script, monkeypatch, tmp_path, True)
    assert name == 'vgm2wav.exe'
    assert cmd[0] == 'make' and cmd[-1] == 'WINDOWS=1'
    assert '\\' not in cmd[2]
    assert '-static' in env['LDFLAGS'].split()
    assert env['CFLAGS'] == '-std=gnu11'

  def test_posix_build_command_is_unchanged(self, build_script, tmp_path,
                                            monkeypatch):
    cmd, env, name = self._run_build(build_script, monkeypatch, tmp_path,
                                     False)
    assert cmd == ['make', '-C', str(tmp_path), 'vgm2wav']
    assert 'LDFLAGS' not in env
    assert name == 'vgm2wav'

  def test_mingw32_make_is_accepted(self, build_script, tools):
    tools.remove('make')
    tools.add('mingw32-make')
    assert build_script.find_make(True) == 'mingw32-make'

  @pytest.mark.parametrize('tool', ['make', 'gcc', 'sh', 'mkdir'])
  def test_missing_tool_is_reported_before_fetching(
      self, build_script, tools, tool, tmp_path, monkeypatch):
    tools.remove(tool)
    monkeypatch.setattr(build_script.platform, 'system', lambda: 'Windows')
    monkeypatch.setattr(build_script, 'fetch_source_sparse',
                        lambda *a: pytest.fail('fetched'))
    with pytest.raises(build_script.MissingToolchain, match=tool + ' not'):
      build_script.main(['--out-dir', str(tmp_path / 'out')])

  def test_patched_files_keep_lf_endings(self, build_script, src_tree):
    """Text mode would rewrite the Makefile with CRLF on Windows."""
    build_script.prepare_source(str(src_tree), False, is_macos=False)
    for name in ('Makefile', 'VGMPlay_AddFmts.c'):
      assert b'\r' not in (src_tree / name).read_bytes()


class TestSourceOnlyRetrieval:
  """No third-party musical recording may be written to disk.

  VGMPlay 0.40.8 bundles two sample recordings under ``VGMPlay/XMasFiles/``.
  Neither is needed to compile ``vgm2wav``.
  """

  #: Exactly what the pinned 0.40.8 source carries under XMasFiles/, by name
  #: and size. Two of these are .h files holding song data as C arrays, which
  #: is why the exclusion is by directory rather than by file extension.
  BUNDLED = {
      'VGMPlay/XMasFiles/SWJ-SQRC01_1C.h': 38897,
      'VGMPlay/XMasFiles/SWJ-SQRC01_1C_trimmed_optimized.vgz': 6408,
      'VGMPlay/XMasFiles/WEWISH.CMF': 8773,
      'VGMPlay/XMasFiles/XMasBonus.h': 219861,
      'VGMPlay/XMasFiles/clyde1_1.dro': 7667,
      'VGMPlay/XMasFiles/lem_xmas_001_jb.dro': 12544,
      'VGMPlay/XMasFiles/lemmings_012_tim7.vgm': 13638,
      'VGMPlay/XMasFiles/rudolph.dro': 5201,
  }

  @pytest.mark.parametrize('name', [
      'song.vgm', 'song.vgz', 'a.MP3', 'b.Wav', 'c.mid', 'd.midi',
      'e.ogg', 'f.flac', 'list.m3u', 'list.m3u8', 'g.dro', 'h.CMF',
      'XMasFiles/lemmings_012_tim7.vgm',
      'XMasFiles/SWJ-SQRC01_1C_trimmed_optimized.vgz',
  ])
  def test_media_is_recognized(self, build_script, name):
    assert build_script.is_media(name)

  @pytest.mark.parametrize('name', sorted(BUNDLED))
  def test_every_bundled_asset_is_excluded(self, build_script, name):
    """Including the two .h files, which no extension list would catch."""
    assert build_script.is_excluded(name)

  @pytest.mark.parametrize('name', [
      'VGMPlay/XMasFiles/x', 'vgmplay-legacy-0.40.8/VGMPlay/XMasFiles/x',
      'a/b/VGMPlay/XMasFiles/deep/er.bin',
  ])
  def test_exclusion_matches_with_or_without_an_archive_prefix(
      self, build_script, name):
    assert build_script.is_excluded(name)

  @pytest.mark.parametrize('name', [
      'VGMPlay/Makefile', 'VGMPlay/VGMPlay.c', 'VGMPlay/chips/nes_apu.c',
      'VGMPlay/XMasFilesNot/x.c', 'XMasFiles.c',
  ])
  def test_exclusion_does_not_overreach(self, build_script, name):
    assert not build_script.is_excluded(name)

  def test_sparse_patterns_exclude_every_excluded_dir(self, build_script):
    patterns = build_script.sparse_patterns()
    assert patterns[0] == '/*'
    for d in build_script.EXCLUDED_DIRS:
      assert '!/{}/'.format(d) in patterns

  def test_the_pin_is_a_commit_id_not_a_tag(self, build_script):
    """A tag is a mutable reference; the pin must be the content itself."""
    commit = build_script.VGMPLAY_GIT_COMMIT
    assert len(commit) == 40
    assert all(c in '0123456789abcdef' for c in commit)
    assert build_script.VGMPLAY_GIT_REV == commit

  @pytest.mark.parametrize('name', [
      'Makefile', 'VGMPlay.c', 'Stream.c', 'VGMPlay.h', 'vgm2wav.c',
      'chips/nes_apu.c', 'README.md', 'notvgm', 'vgm', 'x.vgmc',
  ])
  def test_source_is_not_treated_as_media(self, build_script, name):
    assert not build_script.is_media(name)

  def _archive(self, tmp_path, names):
    import tarfile
    path = tmp_path / 'src.tar.gz'
    with tarfile.open(path, 'w:gz') as tf:
      for name in names:
        member = tarfile.TarInfo(name)
        member.size = 4
        tf.addfile(member, io.BytesIO(b'xxxx'))
    return path

  def test_extraction_filter_drops_media_and_keeps_source(self, build_script,
                                                          tmp_path):
    import tarfile
    names = ['VGMPlay/Makefile', 'VGMPlay/VGMPlay.c',
             'VGMPlay/chips/nes_apu.c'] + sorted(self.BUNDLED)
    archive = self._archive(tmp_path, names)
    out = tmp_path / 'out'
    with tarfile.open(archive, 'r:gz') as tf:
      tf.extractall(out, filter=build_script._source_only_filter)
    extracted = sorted(
        os.path.relpath(os.path.join(d, f), out).replace(os.sep, '/')
        for d, _, fs in os.walk(out) for f in fs)
    assert extracted == ['VGMPlay/Makefile', 'VGMPlay/VGMPlay.c',
                         'VGMPlay/chips/nes_apu.c']
    build_script.assert_no_media(str(out))

  def test_extraction_filter_still_refuses_path_traversal(self, build_script,
                                                          tmp_path):
    import tarfile
    archive = self._archive(tmp_path, ['../escape.c'])
    with tarfile.open(archive, 'r:gz') as tf:
      with pytest.raises(tarfile.OutsideDestinationError):
        tf.extractall(tmp_path / 'out',
                      filter=build_script._source_only_filter)

  def test_strip_media_removes_media_from_a_clone(self, build_script,
                                                  tmp_path):
    root = tmp_path / 'clone'
    (root / 'VGMPlay' / 'XMasFiles').mkdir(parents=True)
    (root / 'VGMPlay' / 'Makefile').write_text('all:\n')
    for name in self.BUNDLED:
      (root / name).write_bytes(b'\x00' * 8)
    removed = build_script.strip_media(str(root))
    assert removed == sorted(n.replace('/', os.sep) for n in self.BUNDLED)
    assert list((root / 'VGMPlay' / 'XMasFiles').iterdir()) == []
    assert (root / 'VGMPlay' / 'Makefile').exists()
    build_script.assert_no_media(str(root))

  def test_assert_no_media_reports_a_violation(self, build_script, tmp_path):
    (tmp_path / 'leaked.vgm').write_bytes(b'Vgm ')
    with pytest.raises(RuntimeError, match='Source-only retrieval violated'):
      build_script.assert_no_media(str(tmp_path))

  @pytest.mark.skipif(
      not os.environ.get('NESMDB_VGMPLAY_TARBALL'),
      reason='set $NESMDB_VGMPLAY_TARBALL to check the real pinned archive')
  def test_real_tarball_contains_exactly_the_known_assets(self, build_script):
    """Guards against the pin acquiring new musical material unnoticed."""
    import tarfile
    with tarfile.open(os.environ['NESMDB_VGMPLAY_TARBALL'], 'r:gz') as tf:
      found = {m.name.split('/', 1)[1]: m.size for m in tf.getmembers()
               if m.isfile() and (build_script.is_excluded(m.name)
                                  or build_script.is_media(m.name))}
    assert found == self.BUNDLED


class TestRetrievalSafeguards:
  """The guard rails that make source-only retrieval enforceable.

  These cover the version gate, the fetch-free verification primitive and
  the refusal to download an archive -- i.e. the ways the exclusion could be
  silently defeated.
  """

  @pytest.mark.parametrize('text, expected', [
      ('git version 2.47.3', (2, 47, 3)),
      ('git version 2.22.0', (2, 22, 0)),
      ('git version 2.34.1', (2, 34, 1)),
      ('git version 2.39.5 (Apple Git-154)', (2, 39, 5)),
      ('git version 2.45.2.windows.1', (2, 45, 2)),
      ('git version 2.30', (2, 30, 0)),
      ('git version 2', (2, 0, 0)),
  ])
  def test_version_parsing(self, build_script, text, expected):
    assert build_script.parse_git_version(text) == expected

  @pytest.mark.parametrize('text', ['', 'not a version', 'git version x.y'])
  def test_unparseable_version(self, build_script, text):
    assert build_script.parse_git_version(text) is None

  @pytest.mark.parametrize('version', [
      (2, 21, 0), (2, 19, 1), (2, 0, 0), (1, 9, 5),
  ])
  def test_old_git_refuses_before_fetching(self, build_script, version):
    with pytest.raises(build_script.UnsafeRetrieval) as excinfo:
      build_script.require_safe_retrieval(version)
    message = str(excinfo.value)
    assert 'Refusing to fetch' in message
    assert '--src-tree' in message            # the documented way out
    assert build_script._vstr(build_script.MIN_GIT_VERSION) in message

  def test_missing_git_refuses_before_fetching(self, build_script):
    with pytest.raises(build_script.UnsafeRetrieval, match='git was not found'):
      build_script.require_safe_retrieval(None)

  @pytest.mark.parametrize('version', [
      (2, 22, 0), (2, 34, 1), (2, 36, 0), (2, 47, 3), (3, 0, 0),
  ])
  def test_supported_git_is_accepted(self, build_script, version):
    assert build_script.require_safe_retrieval(version) == version

  def test_ubuntu_2204_git_is_supported(self, build_script):
    """Ubuntu 22.04 LTS ships git 2.34.1; the floor must not exclude it.

    This is why the sparse rules are written to .git/info/sparse-checkout
    rather than via `git sparse-checkout set --no-cone`, which needs 2.35.
    """
    assert (2, 34, 1) >= build_script.MIN_GIT_VERSION

  def test_minimum_is_below_the_no_lazy_fetch_version(self, build_script):
    """The verification must not depend on GIT_NO_LAZY_FETCH (git >= 2.36).

    If the floor were raised to 2.36 this test would be pointless; it exists
    to record that the safe path works on older git too.
    """
    assert build_script.MIN_GIT_VERSION < build_script.GIT_NO_LAZY_FETCH_VERSION

  def test_verification_never_asks_for_an_excluded_object(self, build_script):
    """`cat-file --batch-all-objects` enumerates; it cannot lazily fetch.

    A verification that looked an excluded object up by name would fetch the
    very bytes it is asserting were never fetched, on any git that ignores
    GIT_NO_LAZY_FETCH.
    """
    import inspect
    src = inspect.getsource(build_script.local_object_ids)
    assert '--batch-all-objects' in src
    # No oid is ever piped in for lookup.
    assert 'input=' not in src
    assert 'input=' not in inspect.getsource(
        build_script.assert_blobs_never_fetched)

  def test_script_has_no_archive_download_path(self, build_script):
    """The archive must come from the caller, never from the network."""
    source = pathlib.Path(_SCRIPT).read_text()
    assert 'urllib' not in source
    assert not hasattr(build_script, 'download')

  def test_recorded_url_is_provenance_only(self, build_script):
    """VGMPLAY_URL is kept for the record but must not be fetched."""
    assert build_script.VGMPLAY_URL.endswith('.tar.gz')
    source = pathlib.Path(_SCRIPT).read_text()
    assert 'urlopen' not in source
    assert 'urlretrieve' not in source

  def test_sparse_rules_are_written_before_any_fetch(self, build_script):
    """Ordering is the whole safeguard: rules first, then fetch."""
    import inspect
    src = inspect.getsource(build_script.fetch_source_sparse)
    # Compare executable lines only; the docstring mentions these names too.
    body = '\n'.join(l for l in src.split('\n')
                     if l.strip().startswith(('_git(', 'version =', 'with open',
                                              'os.makedirs', 'f.write')))
    assert body.index('version =') < body.index('core.sparseCheckout')
    assert body.index('core.sparseCheckout') < body.index("'fetch'")
    assert body.index('f.write') < body.index("'fetch'")

  def test_leaked_blob_is_detected(self, build_script, tmp_path, monkeypatch):
    """If an excluded blob did land locally, the assertion must fail."""
    monkeypatch.setattr(build_script, 'excluded_blob_ids',
                        lambda repo, paths=None: [('VGMPlay/XMasFiles/x.vgm',
                                                   'dead' * 10)])
    monkeypatch.setattr(build_script, 'local_object_ids',
                        lambda repo: {'dead' * 10})
    with pytest.raises(RuntimeError, match='were fetched after all'):
      build_script.assert_blobs_never_fetched(str(tmp_path))

  def test_empty_exclusion_listing_is_an_error(self, build_script, tmp_path,
                                               monkeypatch):
    """An empty listing means the pin or the exclusion list moved."""
    monkeypatch.setattr(build_script, 'excluded_blob_ids',
                        lambda repo, paths=None: [])
    with pytest.raises(RuntimeError, match='found no entries'):
      build_script.assert_blobs_never_fetched(str(tmp_path))
