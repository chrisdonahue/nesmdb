"""Tests for the source patches applied by ``scripts/build_vgm2wav.py``.

The VGMPlay sources are not vendored, so each test builds a minimal stand-in
tree containing only the lines the patches anchor on, laid out as in the
pinned 0.40.8 release (including its CRLF line endings in the C files). The
macOS patch set is exercised on every host via ``is_macos=True``.

Skipped when ``scripts/`` is absent, e.g. when the suite is run against an
installed wheel from outside a source checkout.
"""

import importlib.util
import os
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
