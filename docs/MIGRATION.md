# NES-MDB Python 3 migration report

**Baseline:** upstream `master` at
[`7cef4858ddfc1cd986583e6083f138800cbcf0cd`](https://github.com/chrisdonahue/nesmdb/commit/7cef4858ddfc1cd986583e6083f138800cbcf0cd)
("Update README.md", 2024-12-22), version `0.1.8`.
**This tree:** version `0.2.2`, branch `modernize/windows11`.
(`0.2.2` adds Windows, see §6; `0.2.0` was the Linux-only revision; `0.2.1` adds the macOS
qualification and the source-only retrieval fix. The library code under
`nesmdb/` is unchanged between them.)

**Scope.** Python 3 compatibility, dependency modernization, packaging,
regression testing and documentation. The conversion algorithms, format
definitions, public function signatures, serialized schemas and NES APU
semantics are the original authors'; none were redesigned. No musical
functionality was added, and the MIDI contract was not extended. Retrieval is
source-only throughout: no musical material is written to disk, by the test
suite or by the native renderer build.

---

## Contents

1. [What changed, by requirement](#1-what-changed-by-requirement)
2. [Defects found and fixed](#2-defects-found-and-fixed)
3. [Deliberate behaviour changes](#3-deliberate-behaviour-changes)
4. [What was preserved](#4-what-was-preserved)
5. [Dependencies](#5-dependencies)
6. [The native renderer](#6-the-native-renderer)
7. [Testing](#7-testing)
8. [Outstanding limitations](#8-outstanding-limitations)
9. [Files](#9-files)

---

## 1. What changed, by requirement

### Legacy syntax

Python 2 `print` statements in `convert.py`, `cycle.py` and `setup.py` became
`print()` calls. Diagnostics (the output-directory warning, per-file failure
banners, "Must specify --score_rate") now go to `stderr`, so piping stdout
stays clean. `xrange` became `range` in `rawsco.py`, `exprsco.py`,
`blndsco.py` and `midi.py`. Bare `except:` became `except Exception:`, so
`KeyboardInterrupt` is no longer swallowed by the batch loop.

### Implicit relative imports

`nesmdb/__init__.py` (`import apu`), `nesmdb/vgm/__init__.py`
(`from vgm_ndr import ...`) and `nesmdb/score/__init__.py` became absolute
imports. Star imports (`from nesmdb.apu import *`,
`from nesmdb.vgm.bintypes import *`) were replaced with explicit import
lists, which both removes the leakage of `binascii` and `struct` into the
VGM modules and makes the binary/text boundary visible at each call site.
`bintypes` now declares `__all__`.

### `cPickle`

Replaced by [`nesmdb/serialize.py`](../nesmdb/serialize.py), a thin wrapper
over the standard `pickle` that adds a legacy fallback (§"Binary vs Unicode"
below) and pins the write protocol to 4. The CLI uses it for every `.pkl`
read and write.

### Deprecated and removed standard-library APIs

| Removed API | Where | Replacement |
|---|---|---|
| `distutils.spawn.find_executable` | `vgm/vgm_to_wav.py` | `shutil.which` — `distutils` was removed in Python 3.12 (PEP 632) |
| `pkg_resources` | `vgm/vgm_to_wav.py` | deleted; the import was unused |
| `scipy.misc.imsave` | `convert.py` | deleted; the import was unused |
| `cPickle` | `convert.py` | `nesmdb.serialize` |
| `urllib.urlretrieve` | `setup.py` | `urllib.request.urlopen` in `scripts/build_vgm2wav.py` |
| `tarfile.extractall` without a filter | `setup.py` | `filter='data'`, which rejects absolute paths and traversal |

### Iterator and dictionary semantics

Audited every `dict.items()`, `dict.values()`, `zip()`, `filter()` and
`map()`. Only four sites actually needed materializing, and each has a
reason:

* `midi.py`: `notes[i] = list(zip(note_starts, note_ends))` — consumed twice.
* `convert.py`: `tqdm(list(zip(fps, out_fps)))` — `tqdm` needs a length.
* `cycle.py`: `dists = list(vgm_fp_to_dist.values())` — passed to
  `np.mean`/`np.std` and `len()`.
* `nd_txt.py`: `filter(...)` → list comprehension.

The rest are read-only iterations that work unchanged; they were left alone
rather than wrapped in `list()` for its own sake. `apu.func_to_bitmask` and
`func_to_offset` iterate a dict of unique keys, so Python 3.7+ insertion
ordering makes them deterministic where Python 2 did not.

### Binary versus Unicode string handling

This was the substantive part of the port, and the part issue #5 flagged as
unsolved. Python 2 used `str` as both the binary and the text type, so
`vgm[i]` yielded a one-character `str`, `binascii.hexlify` returned `str`,
and `struct.pack('B', x)[0]` returned one byte. The codebase relied on all
three.

The boundary is now explicit and documented in
[`nesmdb/vgm/bintypes.py`](../nesmdb/vgm/bintypes.py). There are exactly
three representations:

* **binary** — `bytes` (or any buffer). What a `.vgm` file is.
* **hex text** — lowercase ASCII `str`, two characters per byte. What NDR and
  NDF store register addresses and values as, and what `nd_to_txt` writes.
* **int**.

Every helper documents which pair it converts, and the rule for callers is
stated: one byte of binary is `vgm[i:i+1]`, never `vgm[i]`.

Consequences in the codecs:

* `vgm_ndr.py` slices rather than indexes, and reads a 16-bit wait as
  `b2lus(vgm_data[i:i+2])` instead of concatenating two one-character
  strings.
* `ndr_to_vgm` builds a `bytearray` instead of a list of one-character
  strings re-flattened with `''.join`. `vgm_simplify` likewise, which also
  lets `del vgm[i]` keep working.
* Hex text stays `str`, so `version != '161'`, `byte == '61'`,
  `arg1hex not in valid_registers` and `nd_to_txt`'s `str(f)` all behave as
  they did on Python 2.
* The `('ram', 'c2', payload)` command keeps its payload as `bytes`; it is
  the only binary value in an NDR, and `nd_to_txt` drops it, so the text
  format stays pure text by construction.

For reading pickles written by the original Python 2 package,
`serialize.load` first tries the default (`encoding='ASCII'`, which decodes
Python 2 `str` to `str` — correct for every hex-text field) and retries with
`latin-1` on `UnicodeDecodeError`, which only a genuinely binary `ram`
payload can trigger. `serialize.normalize_legacy_nd` converts such payloads
back to `bytes`.

### Temporary-file portability

`score/midi.py` and `vgm/vgm_to_wav.py` opened a `NamedTemporaryFile` and
then handed its `.name` to another reader/writer. Windows forbids a second
open handle on an open temporary file, so both now use a
`TemporaryDirectory` and a path inside it. The renderer subprocess is also
invoked with an argument list rather than `'...'.format(...).split()`, so
paths containing spaces survive.

### Integer arithmetic and division semantics

Every division site was audited for reliance on Python 2 floor division.
There are none: each one already has a float operand (`1. / fs`,
`nsamps / 44100.`, `i / rate` with `rate = float(rate)`) or an explicit
`int()`. `from __future__ import division` was therefore not needed and no
`//` was introduced. The genuine integer problems were in NumPy, not in
Python — see §2.

---

## 2. Defects found and fixed

Four behavioural defects were found, all confirmed against synthetic input
before and after, and all pinned by a named regression test.

### 2.1 `uint8` timer truncation under NumPy 2 (NEP 50)

`score/rawsco.py`, `rawsco_to_ndf`:

```py
th, tl, volume, du = score[i, j]     # numpy.uint8 scalars
timer = (th << 8) + tl               # 11-bit pulse/triangle timer
```

NumPy 1.x promoted `uint8 << python_int` to `int64` under value-based
casting. NumPy 2's NEP 50 keeps it in `uint8`, so the shift overflows:

| | `np.uint8(7) << 8` | `(th << 8) + tl` with `th=7, tl=255` |
|---|---|---|
| NumPy 1.26.4 | `1792` (`int64`) | `2047` |
| NumPy 2.6.0 | `0` (`uint8`) | `255` |

The timer is used for channel on/off detection
(`if last_timer == 0 and timer != 0`), so with the high byte discarded every
timer that is an exact multiple of 256 looked like silence and the channel
was never enabled. No warning, no error — the rendered audio was simply
missing notes. Fixed by casting out of `uint8` at unpack time, which
restores the NumPy 1.x result exactly and additionally keeps NDF payloads as
plain `int`, so the `.txt` and `.pkl` representations no longer vary with
the installed NumPy version.

The same pass removed a local named `np` (the noise period) that shadowed
the `numpy` import; `16 - np` on a `uint8` also raised an overflow
`RuntimeWarning` under NumPy 2.

Regression: `tests/test_scores.py::TestNumpyPromotionRegression`.

Note that `rawsco_to_exprsco` was already correct here — it casts to `uint16`
before `np.left_shift` — which is why the defect only showed on the
synthesis side.

### 2.2 `scipy.stats.mode` return shape

`score/exprsco.py`, `exprsco_downsample`:

```py
score_low[i, ch, :] = mode(score_slice_ch[on_frames])[0][0]
```

SciPy changed `mode`'s default to `keepdims=False` in 1.11. Before:
`mode(a)[0]` was a `(1, 3)` array and `[0][0]` selected the row of
per-column modes. After: `mode(a)[0]` is a `(3,)` array and `[0][0]` is a
single **scalar** — the mode of the note column — which then broadcasts over
all three fields. Every downsampled frame therefore had its velocity and
timbre overwritten with the note number. Again silent: shapes and dtypes
stayed valid.

Fixed with an explicit `keepdims=True`, which restores the pre-1.11 shape.
Tie-breaking (smallest value wins) is unchanged between versions.

Regression:
`tests/test_scores.py::TestDownsample::test_velocity_and_timbre_survive_downsampling`.

### 2.3 Unreachable `$PATH` lookup for the renderer

`vgm/vgm_to_wav.py` set `bin_fp` to a package-relative path inside a
`try`/`except`, overrode it from `$VGMTOWAV`, then:

```py
if bin_fp is not None:
    if not (os.path.isfile(bin_fp) and os.access(bin_fp, os.X_OK)):
        raise Exception(...)
if bin_fp is None:
    bin_fp = distutils.spawn.find_executable('vgm2wav')
```

`bin_fp` is never `None` at that point, so the `$PATH` branch was dead code
and a `vgm2wav` on `$PATH` was never used; instead the user got
"vgm2wav should be at '<site-packages>/nesmdb/vgm2wav' but it does not
exist". Rewritten as [`nesmdb/renderer.py`](../nesmdb/renderer.py) with a
documented precedence order — see §6.

Regression:
`tests/test_renderer.py::TestDiscoveryOrder::test_path_lookup_is_reachable`.

### 2.4 `TypeError` in adaptive downsampling

`score/exprsco.py`:

```py
def exprsco_downsample(exprsco, rate, adaptive):
  ...
  if abs(rate - 44100.) < 1e-6:   # <-- TypeError when rate is None
    return ...
  if rate is None:                # <-- unreachable
```

`rate=None` selects automatic tempo estimation and is the documented default
of `nesmdb_convert --ndf_to_exprsco_rate`, so `nesmdb_convert
ndf_to_exprsco` crashed whenever the flag was omitted — on Python 2 as well.
The guard is now `None`-safe and the estimator is reachable; with too few
note onsets it reports the intended `Too few intervals (...) to estimate
tempo`.

Regression:
`tests/test_scores.py::TestDownsample::test_adaptive_rate_no_longer_raises_type_error`
and `tests/test_cli.py::...::test_default_exprsco_rate_no_longer_crashes`.

### Also fixed, smaller

* `exprsco_to_midi` wrote its triangle-velocity fix-up through the
  `np.split` view into the caller's array. Output bytes are identical; the
  side effect is gone.
* `save_vgmwav` scaled the caller's array in place (`wav *= 32767.`). Bytes
  written are identical.
* `vgm_to_wav` treated only *positive* subprocess exit codes as failure, so
  a renderer killed by a signal (negative code) was reported as success and
  then failed on a missing WAV. Any non-zero code is now a failure, and the
  renderer's `stderr` is included in the message.
* Pulse/CC values handed to `pretty_midi` were `numpy.uint8`; modern `mido`
  rejects NumPy integer types when packing MIDI messages.

---

## 3. Deliberate behaviour changes

Everything in this list is a change a caller could observe. Each is
intentional.

| Change | Rationale |
|---|---|
| Python 2.7 is no longer supported | Required by the assignment; `python_requires = ">=3.12"` |
| Truncated/malformed VGM input raises `ValueError` with a message, rather than `IndexError`/`struct.error` | Unknown commands still raise `NotImplementedError`, as before. All are `Exception` subclasses, so existing `except Exception` handlers are unaffected |
| `convert._verify_type` raises `ValueError` instead of bare `Exception` | A refinement, not a widening |
| `nesmdb_convert` returns exit code `1` for a rejected extension, a batch without `--out_dir`, or any per-file failure | Previously it either printed a traceback and exited `1`, or printed per-file tracebacks and exited `0`. Batch mode still continues past a failing file |
| `nesmdb.convert.main` accepts an optional `argv` and returns an exit code | Additive; the console-script entry point is unchanged |
| `nesmdb.cycle` gained a `main()` | Makes `python -m nesmdb.cycle` work and its exit code testable; the `__main__` behaviour is otherwise unchanged |
| `vgm_to_wav` gained a `renderer=None` keyword | Additive and backward compatible |
| NDF payloads from `rawsco_to_ndf` are `int` rather than `numpy.uint8` | Required by the NEP 50 fix; `str()` of both is identical, so the `.txt` format is unaffected. `.pkl` files written by this version store `int` |
| Pickles are written with protocol 4 rather than protocol 0 | Protocol 0 was `cPickle`'s default; 4 is smaller, faster and readable by every supported Python. Reading is unaffected: `serialize.load` reads any protocol, including Python 2 pickles |
| The `nesmdb.tests` package no longer exists | Tests moved to a top-level `tests/` directory, which also keeps them out of the wheel |
| Installing the package no longer builds VGMPlay | §6 |

Not changed, though both are arguably wrong: `save_vgmwav` clips to
`[-32768, 32767]` while the CLI's WAV writer clips to `[-32767, 32767]`, and
`ndr_to_vgm` emits a zero-length `0x61 00 00` wait for a `('wait', 0)`
command. Both are byte-visible, so they were left exactly as they were.

---

## 4. What was preserved

Verified by the regression suite rather than by inspection:

* **Public signatures.** Every function exported by `nesmdb.vgm`,
  `nesmdb.score`, `nesmdb.convert` and `nesmdb.cycle` keeps its name and
  parameters, including `exprsco_downsample`'s unused `adaptive` argument
  and `vgm_cycle`'s unused `keep_wav`.
* **Serialized schemas.** NDR, NDF and NLM tuple layouts; the
  `(clock, rate, nsamps, array)` and `(rate, nsamps, array)` score tuples;
  `uint8` dtypes; `(n, 4, 4)`, `(n, 4, 3)` and `(n, 4)` shapes.
* **The `.txt` format**, field for field, including the `//` comment and
  blank-line handling.
* **VGM semantics.** Register addresses and values, command ordering, wait
  durations (short `0x7n`, long `0x61`, NTSC `0x62` = 735, PAL `0x63` = 882),
  adjacent-wait collapsing, total sample counts, the 1.61 header layout and
  every header field the original wrote, the NTSC (1789772/1789773 Hz) and
  PAL (1662607 Hz) clock rates, and the FDS/dual-chip rejections.
* **Channel mapping and filtering.** `vgm_simplify`'s `nop1`/`nop2`/`notr`/
  `nono`/`nodm` flags, its `0x54`/`0xa0`/`0x67` deletions and its `delcmds`
  accounting (which counts DMC and data-block commands but not
  expansion-chip ones).
* **NLM lossiness.** `_DELETE` still drops exactly `ch_dm` and `fc_iq`, and
  `_VOLATILE` still preserves repeated length-counter loads, channel enables
  and the frame-counter mode. A test asserts the round trip loses those two
  bits and nothing else.
* **The `nesmdb_convert` CLI.** All 24 conversion names, all flags, all
  input/output extension pairs, and the batch/single-file output naming.
* **The MIDI contract.** Four named instruments, `no` as a drum track,
  velocity on note-on and CC 11, timbre on CC 12, the sentinel 1/1 time
  signature carrying the sample count, 22050 ticks/beat, initial tempo 120.
  Not extended.
* **Attribution and licensing.** MIT, Chris Donahue; see `LICENSE.txt` and
  `NOTICE`.

---

## 5. Dependencies

Declared in `pyproject.toml`; the tested matrix is in
[`QUALIFICATION.md`](QUALIFICATION.md).

| Package | Bound | Why that floor | Qualified at |
|---|---|---|---|
| numpy | `>=1.26` | oldest with Python 3.12 wheels | 1.26.4 and 2.6.0 |
| scipy | `>=1.11` | oldest with Python 3.12 wheels (`stats.mode` has taken `keepdims` since 1.9) | 1.11.4 and 1.18.1 |
| pretty_midi | `>=0.2.11` | 0.2.10 and earlier `import pkg_resources`, absent from a default 3.12+ environment | 0.2.11 and 0.2.11.post0 |
| tqdm | `>=4.67` | oldest free of `datetime.utcfromtimestamp()`, deprecated in 3.12 | 4.67.1 and 4.70.2 |
| librosa | `>=0.10`, **optional** (`[eval]`) | first release with the keyword-only `melspectrogram(y=...)` signature | 1.0.1 and 1.1.0 |

**No upper bounds.** Every incompatibility found was fixed in the source
(NEP 50, `keepdims`, keyword-only librosa), not pinned around, and CI
qualifies the latest release of each dependency on every supported Python
version. Pinning to an older NumPy or SciPy would have hidden §2.1 and §2.2
rather than fixing them.

**Dropped:** `Pillow` (present only for the unused `scipy.misc.imsave`
import), `nose` (replaced by pytest), and `six` (added by PR #11, never
imported).

**Why librosa is optional.** It is used by exactly one function,
`nesmdb.cycle.vgm_dist`, which computes a log-Mel distance for evaluating
round-trip fidelity. It pulls in `numba`, which lags new CPython releases by
months — it has no Python 3.15 support today — and making it mandatory would
block installation on the newest interpreter for a function most users never
call.

---

## 6. The native renderer

### Installation no longer builds it

The original `setup.py` subclassed both `install` and `develop` to download
a VGMPlay tarball into `/tmp/build_vgmplay`, patch its Makefile, run `make`,
and copy the binary next to the installed package. So `pip install nesmdb`
required a C toolchain and network access, could not produce a wheel usable
on another machine, and failed outright if the build failed — which, as of
GCC 10, it always does (below).

`pip install .` now compiles nothing and fetches nothing beyond PyPI.
Rendering is the only feature that needs the binary, and
[`scripts/build_vgm2wav.py`](../scripts/build_vgm2wav.py) builds it on
demand.

### Can VGMPlay 0.40.8 still be built?

Yes, with two patches. 0.40.8 is kept rather than replaced so that rendered
audio matches the published corpus; any substitute renderer would need its
own acoustic qualification, which is out of scope here.

Both failures were reproduced and both fixes verified on this machine, with
GCC 7.3.1 (pre-`-fno-common`, pre-C23) and GCC 16 (both defaults changed):

| Build | Result |
|---|---|
| GCC 7.3.1, unpatched (plus `USE_LIBAO` off) | links, renders correctly |
| GCC 16, compiler defaults | `chips/../stdbool.h:12:25: error: 'bool' cannot be defined via 'typedef'` |
| GCC 16, `-std=gnu11`, unpatched | `ld: obj/VGMPlay_AddFmts.o:(.bss+0x4): multiple definition of 'VGMEnd'; obj/VGMPlay.o:(.bss+0x2a): first defined here` |
| GCC 16, `-std=gnu11`, `extern bool VGMEnd;` | links, renders correctly |

1. **C23.** VGMPlay ships a private `stdbool.h` containing
   `typedef ... bool`, which C23 forbids. Some recent compilers default to
   C23 — observed here with GCC 16; Apple clang 21 still defaults to gnu17,
   so this is a per-toolchain behaviour rather than a version rule. The script pins `-std=gnu11` (not `gnu17`, which GCC 7 does not
   accept).
2. **`-fno-common`.** `bool VGMEnd;` is defined at `VGMPlay.c:398` and again
   at `VGMPlay_AddFmts.c:120`. GCC 10 made `-fno-common` the default, so the
   two tentative definitions collide. The script applies upstream VGMPlay's
   own post-0.40.8 fix, `extern bool VGMEnd;`. (`--fcommon` is offered as an
   alternative for comparison.)
3. Plus the two the original already needed: `USE_LIBAO = 1` is disabled
   (`vgm2wav` writes files, it does not play audio), and on macOS the
   `MACOSX = 1` makefile switch is enabled and VGMPlay's private
   `clock_gettime` shim renamed, since modern macOS provides it — a finding
   taken from PR #11.
4. **macOS, found in NESMDB-002.** The Makefile turns `USE_LIBAO` back on
   whenever `MACOSX` is set, so the two PR #11 patches alone fail with
   `'ao/ao.h' file not found`. On macOS the script also removes that forced
   re-enable. It gives `Stream.c`'s unused OSS output path the five
   constants it needs, because macOS has no `<linux/soundcard.h>`. See
   [`QUALIFICATION_MACOS.md`](QUALIFICATION_MACOS.md) §4.

### Pinning and source-only retrieval

The default retrieval is a partial, sparse `git fetch` of the immutable
commit `7e5808f659bef284a10cdaf7c420282c342f428e` — the commit the `0.40.8`
tag names, recorded as a SHA because a tag is a mutable reference while a
commit id *is* the content. The fetched HEAD is verified against that pin and
a mismatch aborts.

The same mechanism enforces source-only retrieval. `--filter=blob:none`
defers blob transfer and a sparse-checkout excludes `/VGMPlay/XMasFiles/`,
the directory of eight bundled sample recordings, so their bytes are never
requested. The build refuses to fetch at all unless git is at least 2.22.0,
and proves the exclusion by enumerating the local object store rather than by
asking git for an excluded object. See
[`QUALIFICATION.md`](QUALIFICATION.md) §4.

`--source PATH` builds from a release archive the caller already holds,
verified against SHA-256 `769a8d50…b552e`; the script has no download path for
archives. `--src-tree` accepts an already-obtained tree for offline or
air-gapped builds. An unpinned clone of the default branch — PR #14's
approach — is never used.

Note the repository was renamed to `vgmrips/vgmplay-legacy` after 0.40.8, so
the extracted directory is `vgmplay-legacy-0.40.8/`.

### Discovery

[`nesmdb/renderer.py`](../nesmdb/renderer.py), first hit wins:

1. an explicit `renderer=` argument to `vgm_to_wav`
2. `nesmdb.renderer.set_renderer(path)`, validated at the point of
   configuration
3. `$NESMDB_VGM2WAV`
4. `$VGMTOWAV` — the variable the original documented, still honoured
5. `vgm2wav` beside the installed `nesmdb` package — the legacy layout the
   original `setup.py` produced
6. `vgm2wav` on `$PATH`

A path that is configured (1–4) but missing or non-executable raises
`RendererNotFound` rather than being skipped, so a typo in `$VGMTOWAV`
surfaces instead of silently selecting a different binary. Steps 5 and 6 are
probes, so an absent packaged binary falls through to `$PATH` — the case the
original could not reach. `describe_discovery()` reports what each step
currently resolves to.

A missing renderer never prevents importing `nesmdb` or running any
non-rendering conversion: discovery happens per call, and
`tests/test_renderer.py::TestImportIsAlwaysPossible` asserts it in a
subprocess with an empty `$PATH` and no environment variables.

---

### Windows

`scripts/build_vgm2wav.py` builds a native `vgm2wav.exe` with MinGW-w64, from
the same pinned revision and with the same `VGMEnd` patch as Linux. It uses
the Makefile's own `WINDOWS=1` switch, so no further source patch is needed.
Changes in the package, all confined to Windows at run time:

* Discovery looks for `vgm2wav.exe`, lets a configured path omit `.exe`, and
  checks that the file really is a Windows program. `os.access(X_OK)` is true
  for any readable file there, so a text file or a Linux binary used to be
  accepted and then fail with `WinError 193`.
* `%PATH%` discovery does not search the current directory, which
  `shutil.which` does on Windows.
* The renderer runs inside its temporary directory and is given bare file
  names. VGMPlay opens files through the ANSI code page, so rendering used to
  fail whenever `%TEMP%` contained characters outside it.
* `nesmdb_convert` and `python -m nesmdb.cycle` expand `*` and `?`, because
  `cmd` and PowerShell do not.

See [`QUALIFICATION_WINDOWS.md`](QUALIFICATION_WINDOWS.md).

---

## 7. Testing

`nose` is gone (it does not run on Python 3.10+). The suite is pytest,
**623 tests**, and is self-contained: `tests/synth.py` assembles VGM 1.61
files from the file-format specification and the APU register map,
independently of `nesmdb`, so a bug in the library cannot be masked by the
fixture. No corpus download and no bundled music is required.

### Upstream assertions

The original `nesmdb/tests/test_formats.py` asserted byte lengths and
log-Mel distance bands against five VGM rips of *Lawn Mower* (NES). Those
files are third-party musical recordings and were removed, so the literal
numbers cannot be reproduced. Their intent is retained with synthetic
fixtures:

| Upstream assertion | Retained as |
|---|---|
| exact simplified / shortened byte lengths | exact byte-length arithmetic in `test_vgm_simplify.py` (`len(out) == len(vgm) - 6*3`, `delcmds == 4`) |
| exact cycled lengths per representation | exact NDR command-list equality, which is strictly stronger |
| NLM round trip is lossless (`total_dist == 0.`) | `test_render_native.py::test_lossless_representations_are_bit_exact` — measured distance is exactly `0.0` for ndr, ndf, nlm and rawsco |
| MIDI ≈ expressive score (`2.20 < avg < 2.24`) | `test_midi_is_an_exact_container_for_exprsco` — the two distances are *equal*, which is the property the band was approximating |
| seprsco and blndsco bands (`12.40–12.42`, `11.95–11.97`) | `test_lossiness_is_ordered` and `test_blending_a_single_voice_is_a_no_op` — relative ordering rather than corpus-specific magnitudes |

No assertion was relaxed to obtain a pass. Where a test initially failed,
the cause was traced before the expectation was changed: three such cases
are recorded in the test comments — pulse timers are 11 bits so MIDI 21 is
unrepresentable; the rawsco/exprsco `nsamps` field always counts 44.1 kHz
samples regardless of frame count; and NLM elides writes that set a field to
the value it already holds, so the round-trip invariant is over the register
file, not the command list.

### Coverage

| Area | File |
|---|---|
| binary parsing/serialization, type boundary, endianness, range checks | `test_bintypes.py` (31) |
| VGM↔NDR, register fidelity, all wait forms, header integrity, malformed input | `test_vgm_ndr.py` (54) |
| channel mapping for every register 0x00–0x17, bitmask/shift decoding, atom ordering, value-range rejection | `test_ndr_ndf.py` (130) |
| NLM redundancy removal, volatile fields, documented lossiness | `test_ndf_nlm.py` (29) |
| simplification, channel isolation, shortening, idempotence | `test_vgm_simplify.py` (31) |
| score shapes/dtypes/pitches, downsampling, NumPy and SciPy regressions | `test_scores.py` (46) |
| MIDI timing, metadata, control changes, round trip | `test_midi.py` (17) |
| text representation | `test_nd_txt.py` (16) |
| modern and legacy Python 2 pickles | `test_serialize.py` (16) |
| CLI conversions, batch mode, exit codes | `test_cli.py` (22) |
| every documented `*_to_wav` CLI path and the README examples (skips without a renderer) | `test_cli_render.py` (12) |
| renderer discovery, misconfiguration, failure | `test_renderer.py` (25) |
| byte-for-byte parity with a literal transcription of the Python 2 `ndr_to_vgm` and `vgm_simplify` | `test_python2_parity.py` (62) |
| native rendering and cycle distance (skips without a renderer) | `test_render_native.py` (20) |

Comparisons are deterministic and structural: exact command lists, exact
byte offsets, exact array contents. Where a conversion is intentionally
lossy, the test states *what* is lost (which bits, which fields) rather than
asserting a tolerance.

Legacy pickle fixtures are assembled opcode by opcode in
`tests/legacy_pickle.py`, because Python 3 cannot emit a Python 2 `str`:
`pickle.dumps(b'...')` produces `SHORT_BINBYTES`, never `SHORT_BINSTRING`.

### Python 2 parity

`tests/test_python2_parity.py` re-implements `ndr_to_vgm` and `vgm_simplify`
exactly as the original did -- list of one-character strings, `''.join`
flattening, `del vgm[i]`, EOF offset adjusted by the deleted byte count --
substituting latin-1 `str` for Python 2 `str`, and asserts the rewritten
`bytearray` versions emit identical bytes. Covered: six command streams, all
seven channel-filter flag combinations, every wait form, data blocks, the
FDS/dual-chip clock flags, every populated header field, and nine `ndr_to_vgm`
edge cases including the 65535-sample wait boundary and the zero-length wait
quirk. 62 assertions, all byte-equal.

This is what justifies the claim that the VGM output is unchanged: it is
checked against the old algorithm, not merely against itself.

---

## 8. Outstanding limitations

Carried over from upstream, not introduced here:

* **DMC / sample playback is not modelled.** `vgm_simplify` deletes DMC
  writes by default (`nodm=True`) and `ndf_to_rawsco` skips the `dm`
  channel. `ndr_to_vgm` raises `NotImplementedError` for `('ram', ...)`
  commands, so a VGM containing a data block cannot be re-serialized from an
  NDR.
* **Loop points are discarded.** `vgm_to_ndr` reads the loop offset and
  comments `TODO: Put loop marker into output sequence`; it does not.
  `vgm_simplify` zeroes the loop fields.
* **Only VGM 1.61, single APU.** Other versions, the Famicom Disk System and
  dual-APU files are rejected with a clear error.
* **GD3 metadata is parsed and discarded.**
* **`ndf_compress` is dead code**, left in place behind upstream's
  `# TODO: consider re-enabling compress`.
* **`vgm_simplify` assumes command data starts at `0xc0`** rather than
  reading the data-offset field at `0x34`. True of every NES-MDB VGM and of
  everything `ndr_to_vgm` writes, but not of VGM in general.
* **`ndf_to_rawsco` is a per-sample Python loop**, so cost is linear in
  audio samples: roughly 0.04 s per 0.5 s of audio here, i.e. minutes for a
  long track. Not changed, because any rewrite would risk the APU semantics.
* **`vgm_cycle(keep_wav=...)` and `exprsco_downsample(adaptive=...)` are
  accepted and ignored.** Kept for signature compatibility.

Introduced by this port:

* **Pickle remains unsafe by nature.** `nesmdb.serialize` documents it and
  adds no sandboxing, because none is possible. The NES-MDB corpus is
  distributed as pickles, so this affects anyone using the dataset. For
  untrusted input, use the `.txt` representation instead.
* **The renderer is not built or shipped for you.** This is the intended
  trade for installability; `scripts/build_vgm2wav.py` is one command.
* **macOS ARM64 — the native renderer is qualified by hardware and by hosted
  CI** (runs 53081663456 and 53227963225; the latter passed 40 tests with 12
  librosa skips and measured a 0.234-cent worst pitch error). **Its two Python
  regression jobs have never been allocated a hosted runner**, so that half
  rests on hardware testing only; see
  [`QUALIFICATION_MACOS.md`](QUALIFICATION_MACOS.md) §4b.
* **Windows is qualified on x64 only**, on Windows 11 and on GitHub's
  `windows-latest`. Its known limitations are listed in
  [`QUALIFICATION_WINDOWS.md`](QUALIFICATION_WINDOWS.md).

---

## 9. Files

**Added:** `pyproject.toml`, `MANIFEST.in`, `NOTICE`, `nesmdb/renderer.py`,
`nesmdb/serialize.py`, `nesmdb/_cli.py`, `scripts/build_vgm2wav.py`,
`scripts/qualify_renderer.py`, `scripts/check_native_tests.py`,
`.github/workflows/ci.yml`, `tests/` (15 test modules plus `conftest.py`, `synth.py` and
`legacy_pickle.py`), `docs/` (this file,
`PR_ASSESSMENT.md`, `QUALIFICATION.md`, `QUALIFICATION_MACOS.md`,
`QUALIFICATION_WINDOWS.md`).

**Removed:** `setup.py`, `setup.cfg`, `nesmdb/tests/` (including the five
bundled *Lawn Mower* VGM files).

**Modified:** every module under `nesmdb/`, and `README.md`.

**Untouched:** `LICENSE.txt`, `static/` (README figures and the author's own
generated audio sample; excluded from the sdist and wheel but kept in the
tree, since the README references them).
