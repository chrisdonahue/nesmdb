#!/usr/bin/env python3
"""Build the native ``vgm2wav`` renderer from a pinned VGMPlay revision.

This is deliberately **not** run by ``pip install``. Installing the Python
package never downloads or compiles anything; see the README and
docs/MIGRATION.md.

    python scripts/build_vgm2wav.py --out-dir build/renderer

What gets built
---------------
VGMPlay 0.40.8 -- the exact version the original NES-MDB ``setup.py``
compiled, so that rendered audio matches the published corpus. The release
tarball is pinned by tag *and* verified against a recorded SHA-256; a git
clone of an unpinned branch (as proposed in upstream PR #14) is never used.

Two patches are applied to the pinned source, both recorded in
``docs/MIGRATION.md``:

1. ``VGMEnd`` is defined in both ``VGMPlay.c`` and ``VGMPlay_AddFmts.c``.
   GCC 10 (2020) made ``-fno-common`` the default, so the duplicate tentative
   definitions now collide at link time::

       multiple definition of `VGMEnd'

   Upstream VGMPlay fixed this after 0.40.8 by adding ``extern``; the same
   one-word change is applied here, which keeps the pin intact. Building
   with ``-fcommon`` is offered as ``--fcommon`` for comparison.
2. The C standard is pinned to ``gnu11``. VGMPlay 0.40.8 ships a private
   ``stdbool.h`` containing ``typedef ... bool``, which C23 forbids, and
   GCC 14+ / Clang 18+ default to C23::

       error: 'bool' cannot be defined via 'typedef'

3. ``USE_LIBAO`` is disabled (``vgm2wav`` writes files, it does not play
   audio), and on macOS the ``MACOSX`` makefile switch is enabled and
   VGMPlay's private ``clock_gettime`` shim renamed, because modern macOS
   provides ``clock_gettime`` itself. ``MACOSX`` forces libao back on, so on
   macOS that re-enable is removed too and ``Stream.c``'s unused OSS output
   path is given the five constants it needs (``MACOS_OSS_SHIM``). The macOS
   binary therefore links only ``libSystem`` and the system ``libz``.

Retrieval is source-only. VGMPlay 0.40.8 bundles two sample recordings
under ``VGMPlay/XMasFiles/`` which are not needed to compile ``vgm2wav``;
they are dropped during extraction (or deleted after a ``--git-rev`` clone)
and never written to disk. The checksum is verified over the whole archive
before extraction, so this does not weaken the pin, and the build asserts
afterwards that no musical material reached the source tree.

Exit status is 0 on success. The resulting path is printed on stdout so it
can be fed straight to ``$NESMDB_VGM2WAV``.
"""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

# --- pinned native source --------------------------------------------------

VGMPLAY_VERSION = '0.40.8'
#: The repository was renamed to `vgmplay-legacy` after 0.40.8; the original
#: `vgmrips/vgmplay` URL still resolves, but the extracted directory carries
#: the new name.
VGMPLAY_URL = (
    'https://github.com/vgmrips/vgmplay-legacy/archive/refs/tags/{}.tar.gz'
    .format(VGMPLAY_VERSION))
#: SHA-256 of the pinned tarball, verified on every build; a mismatch aborts.
#: GitHub generates release tarballs on demand, so if this ever stops matching
#: use --git-rev (below), which pins the content by commit hash instead.
VGMPLAY_SHA256 = (
    '769a8d50154473fe3319136de61272a6faa9f1a5348eba9bb52ae41f679b552e')
VGMPLAY_SUBDIR = os.path.join(
    'vgmplay-legacy-{}'.format(VGMPLAY_VERSION), 'VGMPlay')
#: Pinned commit for the --git-rev fallback: the 0.40.8 tag.
VGMPLAY_GIT_URL = 'https://github.com/vgmrips/vgmplay-legacy.git'
VGMPLAY_GIT_REV = VGMPLAY_VERSION


#: File extensions of musical material. The pinned VGMPlay tarball ships two
#: sample recordings under ``VGMPlay/XMasFiles/``:
#:
#:   VGMPlay/XMasFiles/lemmings_012_tim7.vgm                 13638 bytes
#:   VGMPlay/XMasFiles/SWJ-SQRC01_1C_trimmed_optimized.vgz     6408 bytes
#:
#: Neither is needed to compile ``vgm2wav``, and this project's retrieval
#: policy is source-only: no third-party musical recording is written to
#: disk. They are therefore dropped during extraction rather than merely
#: left unread. The checksum is verified over the *whole* archive before
#: extraction, so skipping members does not weaken the pin.
MEDIA_SUFFIXES = ('.vgm', '.vgz', '.vgm.gz', '.mp3', '.wav', '.mid', '.midi',
                  '.ogg', '.flac', '.m3u', '.m3u8')


def is_media(name):
  """True if an archive member or path is musical material."""
  return os.path.basename(name).lower().endswith(MEDIA_SUFFIXES)


def _source_only_filter(member, path):
  """tarfile extraction filter: apply ``data`` rules, then drop media."""
  member = tarfile.data_filter(member, path)
  if member is None or is_media(member.name):
    return None
  return member


def strip_media(root):
  """Delete any musical material under ``root``. Returns what it removed.

  Used for the ``--git-rev`` path, where a clone brings the same sample
  files a tarball would.
  """
  removed = []
  for dirpath, _, filenames in os.walk(root):
    for name in filenames:
      if is_media(name):
        full = os.path.join(dirpath, name)
        os.remove(full)
        removed.append(os.path.relpath(full, root))
  return sorted(removed)


def assert_no_media(root):
  """Fail loudly if any musical material reached ``root``."""
  found = [os.path.relpath(os.path.join(d, n), root)
           for d, _, fs in os.walk(root) for n in fs if is_media(n)]
  if found:
    raise RuntimeError(
        'Source-only retrieval violated: musical material present under '
        '{}: {}'.format(root, ', '.join(sorted(found))))


def log(msg):
  print(msg, file=sys.stderr)


def download(url, dest):
  log('Downloading {}'.format(url))
  with urllib.request.urlopen(url) as response, open(dest, 'wb') as f:
    shutil.copyfileobj(response, f)


def sha256(path):
  h = hashlib.sha256()
  with open(path, 'rb') as f:
    for chunk in iter(lambda: f.read(1 << 20), b''):
      h.update(chunk)
  return h.hexdigest()


def patch_file(path, replacements, required=True):
  with open(path, 'r', encoding='utf-8', errors='surrogateescape') as f:
    text = f.read()
  for old, new in replacements:
    if old not in text:
      if required:
        raise RuntimeError(
            'Expected to find {!r} in {}; the pinned source does not look '
            'like VGMPlay {}'.format(old, path, VGMPLAY_VERSION))
      continue
    text = text.replace(old, new, 1)
  with open(path, 'w', encoding='utf-8', errors='surrogateescape') as f:
    f.write(text)


#: Written into the source tree on macOS and included by Stream.c in place of
#: <linux/soundcard.h>. With libao disabled, Stream.c compiles its OSS audio
#: output path, which references these five constants. That path is dead code
#: for vgm2wav, which writes WAV files itself and never opens an audio device;
#: were it ever reached, StartStream() returns early because /dev/dsp does not
#: exist on macOS, before any ioctl() using these values is issued.
MACOS_OSS_SHIM_NAME = 'nesmdb_macos_oss.h'
MACOS_OSS_SHIM = """\
/* Generated by nesmdb scripts/build_vgm2wav.py: macOS has no OSS. */
#ifndef NESMDB_MACOS_OSS_H
#define NESMDB_MACOS_OSS_H
#define SNDCTL_DSP_SETFRAGMENT 0
#define SNDCTL_DSP_SETFMT 0
#define SNDCTL_DSP_CHANNELS 0
#define SNDCTL_DSP_SPEED 0
#define AFMT_S16_NE 0
#endif
"""


def prepare_source(src_dir, use_fcommon, is_macos=None):
  """Apply the portability patches described in this module's docstring.

  ``is_macos`` defaults to the host platform; it is a parameter so the
  macOS patch set can be exercised on any host.
  """
  makefile = os.path.join(src_dir, 'Makefile')
  if is_macos is None:
    is_macos = platform.system() == 'Darwin'

  replacements = [('USE_LIBAO = 1', '#USE_LIBAO = 1')]
  patch_file(makefile, replacements, required=False)

  if is_macos:
    # The Makefile re-enables libao whenever MACOSX is set ("Mac OSX
    # requires libAO"), which undoes the edit above and fails with
    #   Stream.c:32:10: fatal error: 'ao/ao.h' file not found
    # vgm2wav needs no audio output, so drop the forced re-enable and supply
    # the OSS constants Stream.c's non-libao path needs (MACOS_OSS_SHIM).
    # These are strict: the source is hash-pinned, so a missing anchor means
    # the patch set is wrong, and silently skipping it would fail later and
    # less clearly.
    patch_file(makefile, [
        ('#MACOSX = 1', 'MACOSX = 1'),
        ('# Mac OSX requires libAO\nUSE_LIBAO = 1',
         '# Mac OSX requires libAO\n#USE_LIBAO = 1  # disabled by nesmdb'),
    ], required=True)
    patch_file(os.path.join(src_dir, 'Stream.c'),
               [('#elif defined(__APPLE__)\n// nothing',
                 '#elif defined(__APPLE__)\n#include "{}"'.format(
                     MACOS_OSS_SHIM_NAME))],
               required=True)
    with open(os.path.join(src_dir, MACOS_OSS_SHIM_NAME), 'w') as f:
      f.write(MACOS_OSS_SHIM)
    # Modern macOS provides clock_gettime; VGMPlay's shim collides with it.
    # (The shim's CLOCK_MONOTONIC/CLOCK_REALTIME macros remain; they are used
    # only by PlayingThread, i.e. live playback, never by vgm2wav.)
    patch_file(os.path.join(src_dir, 'VGMPlay.c'),
               [('int clock_gettime', 'int unused_clock_gettime')],
               required=True)

  if not use_fcommon:
    # VGMPlay 0.40.8 defines `bool VGMEnd;` in both VGMPlay.c (line 398) and
    # VGMPlay_AddFmts.c (line 120). GCC >= 10 defaults to -fno-common, so the
    # two tentative definitions now collide:
    #   /usr/bin/ld: obj/VGMPlay_AddFmts.o:(.bss+0x4): multiple definition of
    #   `VGMEnd'
    # Give the AddFmts one external linkage, which is upstream's own fix
    # (committed after 0.40.8 and never released).
    add_fmts = os.path.join(src_dir, 'VGMPlay_AddFmts.c')
    patch_file(add_fmts, [('\nbool VGMEnd;\n', '\nextern bool VGMEnd;\n')],
               required=True)


#: VGMPlay 0.40.8 ships its own `stdbool.h` with `typedef ... bool`, which is
#: illegal in C23. GCC 14+ and Clang 18+ default to C23, so the standard is
#: pinned. gnu11 is understood by every compiler from GCC 4.7 onward (gnu17
#: would exclude GCC 7, still shipped on some LTS distributions).
C_STANDARD = '-std=gnu11'


def build(src_dir, jobs, use_fcommon, c_standard=C_STANDARD):
  env = dict(os.environ)
  extra = []
  if c_standard:
    extra.append(c_standard)
  if use_fcommon:
    extra.append('-fcommon')
  if extra:
    # The Makefile appends $(CFLAGS) last, so these win.
    env['CFLAGS'] = ' '.join([env.get('CFLAGS', '')] + extra).strip()
  cmd = ['make', '-C', src_dir, 'vgm2wav']
  if jobs:
    cmd.append('-j{}'.format(jobs))
  log('Building: {}'.format(' '.join(cmd)))
  proc = subprocess.run(cmd, env=env)
  if proc.returncode != 0:
    raise RuntimeError(
        'VGMPlay build failed with exit code {}. On Linux you need a C '
        'toolchain plus zlib headers (e.g. `apt install build-essential '
        'zlib1g-dev`); on macOS, the Xcode Command Line Tools '
        '(`xcode-select --install`), which include both.'
        .format(proc.returncode))
  binary = os.path.join(src_dir, 'vgm2wav')
  if not os.path.isfile(binary):
    raise RuntimeError('Build reported success but {} is missing'.format(binary))
  return binary


def main(argv=None):
  parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
  parser.add_argument(
      '--out-dir', default=os.path.join('build', 'renderer'),
      help='directory to copy the built vgm2wav into (default: %(default)s)')
  parser.add_argument(
      '--source', default=None,
      help='use an already-downloaded VGMPlay tarball instead of fetching it')
  parser.add_argument(
      '--src-tree', default=None,
      help='build an already-extracted VGMPlay/ directory and skip download')
  parser.add_argument(
      '--skip-hash-check', action='store_true',
      help='do not verify the tarball checksum (not recommended)')
  parser.add_argument(
      '--fcommon', action='store_true',
      help='build with -fcommon instead of patching the duplicate VGMEnd')
  parser.add_argument(
      '--git-rev', nargs='?', const=VGMPLAY_GIT_REV, default=None,
      metavar='REV',
      help='fetch the pinned revision with git instead of downloading a '
           'tarball (default REV: {})'.format(VGMPLAY_GIT_REV))
  parser.add_argument(
      '--c-standard', default=C_STANDARD,
      help='-std= flag passed to the compiler; pass an empty string to use '
           'the compiler default (default: %(default)s)')
  parser.add_argument('--jobs', type=int, default=None)
  args = parser.parse_args(argv)

  if platform.system() == 'Windows':
    log('WARNING: VGMPlay has no supported Windows build here; use WSL or a '
        'prebuilt vgm2wav.exe and point $NESMDB_VGM2WAV at it.')

  os.makedirs(args.out_dir, exist_ok=True)

  with tempfile.TemporaryDirectory(prefix='nesmdb-vgmplay-') as tmp:
    if args.src_tree:
      src_dir = os.path.abspath(args.src_tree)
    elif args.git_rev:
      # Pinned by revision, never a floating branch.
      clone_dir = os.path.join(tmp, 'src')
      log('Cloning {} at {}'.format(VGMPLAY_GIT_URL, args.git_rev))
      subprocess.run(
          ['git', 'clone', '--quiet', '--depth', '1',
           '--branch', args.git_rev, VGMPLAY_GIT_URL, clone_dir],
          check=True)
      rev = subprocess.run(['git', '-C', clone_dir, 'rev-parse', 'HEAD'],
                           check=True, stdout=subprocess.PIPE,
                           text=True).stdout.strip()
      log('Checked out commit {}'.format(rev))
      removed = strip_media(clone_dir)
      if removed:
        log('Removed bundled musical material: {}'.format(', '.join(removed)))
      src_dir = os.path.join(clone_dir, 'VGMPlay')
      if not os.path.isdir(src_dir):
        raise RuntimeError('Could not find VGMPlay/ in the clone')
    else:
      tarball = args.source
      if tarball is None:
        tarball = os.path.join(tmp, 'vgmplay-{}.tar.gz'.format(VGMPLAY_VERSION))
        download(VGMPLAY_URL, tarball)
      if not args.skip_hash_check:
        digest = sha256(tarball)
        if digest != VGMPLAY_SHA256:
          raise RuntimeError(
              'Checksum mismatch for {}\n  expected {}\n  got      {}\n'
              'Refusing to build unverified native source. Re-run with '
              '--skip-hash-check only if you have verified it yourself.'
              .format(tarball, VGMPLAY_SHA256, digest))
        log('Checksum OK ({})'.format(digest[:16]))
      extract_dir = os.path.join(tmp, 'src')
      with tarfile.open(tarball, 'r:gz') as tf:
        skipped = [m.name for m in tf.getmembers() if is_media(m.name)]
        # The filter applies tarfile's `data` rules -- which refuse absolute
        # paths and traversal, and are the default from Python 3.14 -- and
        # then drops musical material (see MEDIA_SUFFIXES).
        tf.extractall(extract_dir, filter=_source_only_filter)
      if skipped:
        log('Skipped bundled musical material: {}'.format(
            ', '.join(sorted(skipped))))
      src_dir = os.path.join(extract_dir, VGMPLAY_SUBDIR)
      if not os.path.isdir(src_dir):
        candidates = [os.path.join(r, 'VGMPlay')
                      for r, d, _ in os.walk(extract_dir) if 'VGMPlay' in d]
        if not candidates:
          raise RuntimeError('Could not find VGMPlay/ inside {}'.format(tarball))
        src_dir = candidates[0]

    # Belt and braces: whichever retrieval path ran, nothing musical may
    # have landed on disk.
    if not args.src_tree:
      assert_no_media(os.path.dirname(os.path.abspath(src_dir)))

    prepare_source(src_dir, args.fcommon)
    binary = build(src_dir, args.jobs, args.fcommon, args.c_standard)

    out = os.path.abspath(os.path.join(args.out_dir, 'vgm2wav'))
    shutil.copy2(binary, out)
    os.chmod(out, 0o755)

  log('Built VGMPlay {} renderer'.format(VGMPLAY_VERSION))
  log('Use it with: export NESMDB_VGM2WAV={}'.format(out))
  print(out)
  return 0


if __name__ == '__main__':
  sys.exit(main())
