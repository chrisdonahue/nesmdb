#!/usr/bin/env bash
# Targeted macOS verification for the NES-MDB contribution revision.
#
# Scope: the two things the Linux qualification cannot establish for macOS --
# that the source-only retrieval path works there, and that the renderer it
# produces still renders correctly. It is NOT a matrix re-run; it takes a few
# minutes.
#
# Run it on Apple silicon, from a clean clone of the contribution branch:
#
#     git clone -b contrib/upstream-python3 https://github.com/uestraven/nesmdb
#     cd nesmdb
#     bash scripts/verify_macos.sh
#
# Requires: Xcode Command Line Tools (`xcode-select --install`) and a Python
# 3.12-3.14 on PATH. Nothing is installed system-wide; a throwaway virtualenv
# is created under ./.verify-macos and can be deleted afterwards.
#
# Expected outcome: every check prints PASS and the script exits 0. Paste the
# whole transcript back; the numbers matter, not just the exit code.

set -u -o pipefail

REVISION="87b5a67e8355a811d0b23ffc55e127de21f34b13"
EXPECTED_PIN="7e5808f659bef284a10cdaf7c420282c342f428e"
VENV=".verify-macos"
RENDERER="$PWD/build/renderer/vgm2wav"
fails=0

say()  { printf '\n=== %s ===\n' "$*"; }
pass() { printf 'PASS  %s\n' "$*"; }
fail() { printf 'FAIL  %s\n' "$*"; fails=$((fails + 1)); }

say "0. Environment"
sw_vers 2>/dev/null || true
printf 'arch:        %s\n' "$(uname -m)"
printf 'git:         %s\n' "$(git --version)"
printf 'clang:       %s\n' "$(cc --version 2>/dev/null | head -1)"
printf 'python:      %s\n' "$(python3 --version)"
printf 'revision:    %s\n' "$(git rev-parse HEAD)"
if [ "$(git rev-parse HEAD)" = "$REVISION" ]; then
  pass "on the contribution revision"
else
  fail "expected revision $REVISION"
fi
# Case sensitivity of the working volume -- the untested variable.
touch .case_probe_A 2>/dev/null
if [ -e .case_probe_a ]; then printf 'filesystem:  case-INSENSITIVE\n';
else printf 'filesystem:  case-sensitive\n'; fi
rm -f .case_probe_A

say "1. Renderer build via the default source-only retrieval path"
if python3 scripts/build_vgm2wav.py --out-dir build/renderer > /tmp/nesmdb_build.log 2>&1; then
  pass "build succeeded"
else
  fail "build failed -- see /tmp/nesmdb_build.log"
  tail -30 /tmp/nesmdb_build.log
fi

say "2. Retrieval safeguards reported what they should"
grep -q "required for safe retrieval" /tmp/nesmdb_build.log \
  && pass "git version gate ran" || fail "no version-gate line"
if grep -q "Checked out immutable commit $EXPECTED_PIN" /tmp/nesmdb_build.log; then
  pass "pinned revision verified ($EXPECTED_PIN)"
else
  fail "pin not confirmed"; grep -i 'commit' /tmp/nesmdb_build.log || true
fi
n_excluded=$(grep -c 'VGMPlay/XMasFiles/' /tmp/nesmdb_build.log || true)
if [ "$n_excluded" -eq 8 ]; then
  pass "all 8 bundled recordings reported never fetched"
else
  fail "expected 8 excluded objects, log shows $n_excluded"
  grep -A10 'Never fetched' /tmp/nesmdb_build.log || true
fi

say "3. Renderer binary"
if [ -x "$RENDERER" ]; then
  pass "built at $RENDERER"
  file "$RENDERER"
  printf 'sha256:      %s\n' "$(shasum -a 256 "$RENDERER" | cut -d' ' -f1)"
  printf 'links:\n'; otool -L "$RENDERER" 2>/dev/null | tail -n +2 | sed 's/^/             /'
else
  fail "no executable at $RENDERER"
fi

say "4. Package install"
python3 -m venv "$VENV" >/dev/null 2>&1
"$VENV/bin/python" -m pip install -q --upgrade pip >/dev/null 2>&1
if "$VENV/bin/python" -m pip install -q '.[dev]' > /tmp/nesmdb_pip.log 2>&1; then
  pass "pip install '.[dev]' succeeded"
  "$VENV/bin/python" -c "import nesmdb; print('             nesmdb', nesmdb.__version__)"
else
  fail "install failed -- see /tmp/nesmdb_pip.log"; tail -20 /tmp/nesmdb_pip.log
fi

say "5. Native rendering smoke test"
export NESMDB_VGM2WAV="$RENDERER"
if "$VENV/bin/python" -m pytest tests/test_render_native.py tests/test_cli_render.py \
     -q -p no:cacheprovider 2>&1 | tail -5; then
  pass "native rendering tests completed"
else
  fail "native rendering tests reported failures"
fi

say "6. Rendering correctness spot-checks"
"$VENV/bin/python" - <<'PY'
import sys
sys.path.insert(0, 'tests')
import numpy as np, synth
from nesmdb.vgm import vgm_to_wav, vgm_simplify

ok = True
def check(label, cond, detail=''):
    global ok
    print(('PASS  ' if cond else 'FAIL  ') + label + (('  ' + detail) if detail else ''))
    ok &= bool(cond)

wav = vgm_to_wav(synth.build_vgm(synth.score_melody_commands()))
check('four-note melody renders', wav.dtype == np.float32 and wav.ndim == 1,
      'n={} rms={:.4f}'.format(len(wav), float(np.sqrt((wav**2).mean()))))
check('sample count within 1 of nominal', abs(len(wav) - 4 * 5512) <= 1,
      'got {}'.format(len(wav)))
check('audio is not silent', float(np.abs(wav).max()) > 1e-3)
check('rendering is deterministic',
      np.array_equal(wav, vgm_to_wav(synth.build_vgm(synth.score_melody_commands()))))

silent = vgm_to_wav(synth.build_vgm([synth.apu(0x15, 0x00), synth.wait(4410)]))
check('silence renders as digital silence', float(np.abs(silent).max()) == 0.0)

tone = synth.build_vgm([
    synth.apu(0x17, 0x40), synth.apu(0x15, 0x01), synth.apu(0x00, 0xbf),
    synth.apu(0x01, 0x08), synth.apu(0x02, 0xfd), synth.apu(0x03, 0x08),
    synth.wait(44100)])
t = vgm_to_wav(tone)
spec = np.abs(np.fft.rfft(t - t.mean()))
peak = np.fft.rfftfreq(len(t), 1 / 44100.)[int(np.argmax(spec))]
check('sustained A4 peaks near 440 Hz', 435 < peak < 445,
      'peak={:.1f} Hz'.format(peak))

full = synth.build_vgm(synth.all_channel_commands(include_filtered=False))
muted, _ = vgm_simplify(full, nop1=True, nop2=True, notr=True, nono=True)
check('muting every channel silences output',
      float(np.abs(vgm_to_wav(muted)).max()) == 0.0)

print('\nLINUX REFERENCE sha256 for vgm2wav (GCC 7.3.1, -std=gnu11):')
print('  0c48aa369de75b43266626bff9b8ee79108765a4314202cce3cdff2c986fcdc2')
print('A different hash on macOS is EXPECTED -- different compiler and')
print('architecture. What must match is the rendered audio behaviour above.')
sys.exit(0 if ok else 1)
PY
[ $? -eq 0 ] && pass "rendering spot-checks" || fail "rendering spot-checks"

say "Result"
if [ "$fails" -eq 0 ]; then
  printf 'ALL CHECKS PASSED on %s / %s\n' "$(uname -m)" "$(sw_vers -productVersion 2>/dev/null || uname -s)"
  printf 'Clean up with: rm -rf %s build/renderer\n' "$VENV"
  exit 0
fi
printf '%d CHECK(S) FAILED -- paste this transcript back with /tmp/nesmdb_build.log\n' "$fails"
exit 1
