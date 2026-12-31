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
   provides ``clock_gettime`` itself.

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


def prepare_source(src_dir, use_fcommon):
  """Apply the portability patches described in this module's docstring."""
  makefile = os.path.join(src_dir, 'Makefile')
  is_macos = platform.system() == 'Darwin'

  replacements = [('USE_LIBAO = 1', '#USE_LIBAO = 1')]
  if is_macos:
    replacements.append(('#MACOSX = 1', 'MACOSX = 1'))
  patch_file(makefile, replacements, required=False)

  if is_macos:
    # Modern macOS provides clock_gettime; VGMPlay's shim collides with it.
    patch_file(os.path.join(src_dir, 'VGMPlay.c'),
               [('int clock_gettime', 'int unused_clock_gettime')],
               required=False)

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
        'zlib1g-dev`).'.format(proc.returncode))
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
        # filter='data' refuses absolute paths and traversal; it is the
        # default from Python 3.14 and is requested explicitly for 3.12/3.13.
        tf.extractall(extract_dir, filter='data')
      src_dir = os.path.join(extract_dir, VGMPLAY_SUBDIR)
      if not os.path.isdir(src_dir):
        candidates = [os.path.join(r, 'VGMPlay')
                      for r, d, _ in os.walk(extract_dir) if 'VGMPlay' in d]
        if not candidates:
          raise RuntimeError('Could not find VGMPlay/ inside {}'.format(tarball))
        src_dir = candidates[0]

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
