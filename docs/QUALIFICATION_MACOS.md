# macOS qualification (NESMDB-002)

Supplement to [`QUALIFICATION.md`](QUALIFICATION.md), which covers Linux.
Everything below was run on the host described under [Test host](#1-test-host)
against accepted baseline `c59e23beecc19074b75803569c1571e1a591c67d`
(`v0.2.0`) plus the portability fix in [§4](#4-portability-defect-and-fix).
Only synthetic fixtures were used: the checkout excluded
`static/nlm_generated.mp3`, and no corpus file or commercial music was fetched.

---

## 1. Test host

| | |
|---|---|
| OS | macOS 26.7.4 (build 25G429), Darwin 25.6.0 |
| CPU | Apple M3 Pro, arm64, 12 cores; Rosetta 2 present |
| Toolchain | Apple clang 21.0.0 (clang-2100.3.34.2), Command Line Tools 27.0, macOS SDK 27.0, GNU Make 3.81 |
| zlib | system `/usr/lib/libz.1.dylib` (SDK headers); nothing from Homebrew is used by the build |
| Python | CPython 3.12.16, 3.13.18, 3.14.11, 3.15.3 (python-build-standalone via `uv`); also host-installed 3.12.7 (mise) and 3.13.0 (Homebrew) |
| Installers | pip 26.3.1, build 1.6.1, twine 7.0.0 |
| Filesystems | case-sensitive APFS (workspace) and case-insensitive APFS (system volume) |

## 2. Python package

Suite counts are from after this work's additions: 548 tests. That is the
511 accepted tests, plus 10 for the build-script patches, plus 27 native
rendering tests. "Skipped" entries are librosa-only tests when `[eval]` is
not installed. The renderer was present for every row.

> The figures in this section are **as measured on macOS at 548 tests** and
> are deliberately left unchanged. Integration qualification afterwards added
> 27 source-only retrieval tests, taking the suite to 575 on Linux
> (563 + 12 librosa skips without `[eval]`). Those 27 are platform-neutral —
> they exercise `tarfile` filtering and path handling, not the renderer — but
> they have not been run on macOS hardware, so the rows below are not
> restated. The figure is 595 after the pre-fetch retrieval correction.

| Python | wheel | sdist | editable | `[eval]` (librosa) | strict-warning import | CLI |
|---|---|---|---|---|---|---|
| 3.12.16 | 536 passed, 12 skipped | pass | pass | 548 passed (librosa 1.0.1) | clean | pass |
| 3.13.18 | 536 passed, 12 skipped | pass | pass | 548 passed (librosa 1.1.0) | clean | pass |
| 3.14.11 | 536 passed, 12 skipped | pass | pass | 548 passed (librosa 1.1.0) | clean | pass |
| 3.15.3 (not declared) | 536 passed, 12 skipped | — | — | 548 passed (librosa 1.1.0) | clean | pass |
| 3.12.7 host (mise) | 499 passed, 12 skipped at baseline | — | — | — | — | — |
| 3.13.0 host (Homebrew) | 499 passed, 12 skipped at baseline | — | — | — | — | — |
| 3.9.6 `/usr/bin/python3` | refused: `requires a different Python: 3.9.6 not in '>=3.12'` | | | | | |

Dependencies resolved to numpy 2.6.0, scipy 1.18.1, pretty_midi 0.2.11.post0
and tqdm 4.70.2. With `[eval]`, numpy resolved to 2.5.5, numba to 0.68.1 and
llvmlite to 0.50.0. The declared floors (numpy 1.26.4, scipy 1.11.4,
pretty_midi 0.2.11, tqdm 4.67.1) pass on 3.12.16.

**Difference from the Linux record:** `numba 0.68.1` ships a
`cp315-macosx_12_0_arm64` wheel. As a result, `[eval]` installs and fully
passes on Python 3.15 here. QUALIFICATION.md §1 reports that numba does not
support 3.15, and on macOS arm64 that is no longer true.

## 3. Native renderer

### Build

Built with `python scripts/build_vgm2wav.py` from the pinned VGMPlay 0.40.8
tarball, SHA-256 verified. The result is a Mach-O arm64 executable that links
only `/usr/lib/libSystem.B.dylib` and `/usr/lib/libz.1.dylib`.

| Variant (Apple clang 21) | Result |
|---|---|
| baseline script `c59e23b` | **fails**: `Stream.c:32:10: fatal error: 'ao/ao.h' file not found` (see §4) |
| fixed script, defaults (`-std=gnu11`, `extern VGMEnd`) | links; binary SHA-256 `763ea952…5809653` |
| `--c-standard ''` (compiler default, gnu17) | links; **bit-identical binary** |
| `--fcommon` | links; bit-identical binary |
| `--git-rev` (pinned tag by git) | links; bit-identical binary |
| `--jobs 8` | links; bit-identical binary |
| without the `VGMEnd` patch | links; bit-identical binary |
| without the `clock_gettime` rename | **fails**: `VGMPlay.c:53:5: error: conflicting types for 'clock_gettime'` |
| without the libao fix | **fails**: `'ao/ao.h' file not found` |
| without the OSS shim | **fails**: `use of undeclared identifier 'SNDCTL_DSP_SETFRAGMENT'` (and four more) |
| `CFLAGS/LDFLAGS=-arch x86_64` (run under Rosetta 2) | links; renders bit-identically to arm64 |

Apple clang 21 defaults to `-std=gnu17` (`__STDC_VERSION__ == 201710L`) and
to `-fcommon` on Darwin. So neither Linux-motivated patch is needed here.
Both are harmless and change no byte of the output. The statement elsewhere
that "Clang 18+ defaults to C23" does not hold for Apple clang 21.

### Rendering

These results come from the regression suite plus a separate probe. Both use
synthetic VGMs only.

| Property | Result |
|---|---|
| Frequency, pulse 1 / pulse 2 / triangle, four timers each, NTSC and PAL | max error **0.234 cents** against `clock / (16·(t+1))` (pulse) and `clock / (32·(t+1))` (triangle) |
| Timing, every wait form (`0x61`, `0x62`, `0x63`, `0x7n`, `0x61 65535`) | onset is exactly the waited length plus a constant 11-sample output latency; total length is the declared total minus 1, as on Linux |
| Channel isolation | pulse 1 soloed out of a four-channel mix with `vgm_simplify` is **byte-identical** to a pulse-1-only stream; each of p1/p2/tr/noise is audible alone; all muted gives exact digital silence |
| Determinism | 10 renders give 1 distinct output. The output is identical across Python 3.12, 3.14 and 3.15, and across arm64 and x86_64 binaries |
| Log-Mel round-trip distances | ndr/ndf/nlm/rawsco 0.000000; exprsco = midi 3.394103; seprsco = blndsco 20.456526. **These match the Linux figures in QUALIFICATION.md §4 to six decimals** |

### Discovery and failure handling

| Case | Behaviour |
|---|---|
| `$NESMDB_VGM2WAV`, `renderer=` argument, `$PATH`-only discovery, path with spaces | resolved; path with spaces renders identically |
| missing, non-executable or directory path | `RendererNotFound` naming the source of the bad path |
| renderer exits non-zero | `RuntimeError` including its stderr |
| renderer exits 0 without output | `RuntimeError: … exited cleanly but wrote no output` |
| garbage or empty input | `RuntimeError: Invalid return code 1 … failed to open vgm_file` |
| header-only (truncated) VGM | **VGMPlay segfaults**; surfaced as `RuntimeError: Invalid return code -11 …` with empty stderr (see §5) |
| no renderer at all | suite: 489 passed, 59 skipped; import and all non-rendering paths work |

## 4. Portability defect and fix

**Defect.** On macOS, `scripts/build_vgm2wav.py` could not build the
renderer. The script disabled `USE_LIBAO` and enabled `MACOSX = 1`. However,
the pinned Makefile contains:

```make
ifdef MACOSX
ifndef USE_LIBAO
# Mac OSX requires libAO
USE_LIBAO = 1
endif
endif
```

This turns libao back on, and libao is not part of macOS. Supplying libao
would not be enough on its own either: without it, `Stream.c` falls back to
OSS, and `<linux/soundcard.h>` does not exist on macOS. PR #11's two macOS
patches were therefore necessary but not sufficient, and the `renderer-macos`
CI job as written would also fail.

**Fix** (in `prepare_source`, on macOS only). No new dependency:

1. the forced `USE_LIBAO = 1` under `ifdef MACOSX` is commented out;
2. `Stream.c`'s empty `__APPLE__` branch includes a generated
   `nesmdb_macos_oss.h` defining the five OSS constants the non-libao path
   references. That path is dead code for `vgm2wav`, which writes WAV files
   itself. Even if it were reached, `StartStream()` returns `0xC0` when
   `open("/dev/dsp")` fails, which is before any `ioctl`;
3. the macOS patches (`MACOSX`, libao, OSS include, `clock_gettime`) are now
   `required=True`. They used to be skipped silently if their anchor was
   missing, which is how this defect went undetected. The source is
   hash-pinned, so a missing anchor means the patch set is wrong.

Nothing compiled into the APU emulation changes. Linux builds take exactly
the same patch set as before, and `tests/test_build_script.py` asserts this.

**Regression coverage.** `tests/test_build_script.py` builds a stand-in
source tree (with CRLF, as the real C files have) and asserts each macOS and
Linux patch. It also checks the patched Makefile with GNU Make itself
(`MACOSX=[1] USE_LIBAO=[]`), and confirms that a missing anchor aborts the
build. `tests/test_render_native.py::TestRenderingAccuracy` adds 27
platform-independent checks for pitch, wait timing and channel isolation.

## 4a. Retrieval change after this qualification (v0.2.1 contribution branch)

The source-only retrieval correction landed **after** the macOS runs recorded
here, so its macOS status must be stated separately.

**Build inputs are unchanged.** The correction alters only how the VGMPlay
source is *obtained*. `prepare_source` and `build` — every patch, the C
standard, the `USE_LIBAO` and `VGMEnd` edits, the OSS shim — are untouched,
and the pinned revision is the same content. On Linux the resulting binary is
byte-identical across all three retrieval paths
(`0c48aa369de75b43266626bff9b8ee79108765a4314202cce3cdff2c986fcdc2`) and
renders bit-identical audio, so the compiled artefact does not depend on the
retrieval method.

**What could still differ on macOS**, and has *not* been re-verified here:

* Apple Git's version on the target machine must meet the 2.22.0 floor.
  macOS 26 ships Apple Git 2.39, which does; older systems may not, and would
  be refused before fetching rather than degrading.
* Sparse-checkout pattern matching on a **case-insensitive APFS** volume,
  where git sets `core.ignorecase`. This was not exercised.

**Why a silent failure is not possible.** If the sparse rules failed to apply
for any reason, the excluded blobs would be fetched and checked out, and
`assert_blobs_never_fetched` and `assert_no_media` both abort the build.
`tests/test_build_script.py::TestRetrievalSafeguards::test_leaked_blob_is_detected`
covers that path with fakes rather than a live fetch, so the guarantee is
tested without transferring the recordings. A macOS case-handling problem
would therefore surface as a failed build, never as a quietly wrong result.

**Closed by hosted CI.** Run
[53081663456](https://github.com/uestraven/nesmdb/actions/runs/53081663456)
on commit `f8e817e` allocated a hosted macOS ARM64 runner -- the first time
one was assigned -- and the `macos / native renderer` job built `vgm2wav`
through the default source-only retrieval path and ran
`tests/test_render_native.py`: **35 passed, 12 skipped**. The 12 skips are the
`TestCycleDistance` tests, which need librosa; that job installs `.[dev]`
without the `[eval]` extra, so they skip by design.

This confirms on macOS what §4a reasoned about from Linux evidence: the
retrieval path works there, the git version gate is satisfied by Apple Git,
sparse-checkout behaves on the runner's volume, and the renderer the path
produces renders correctly. No local handoff script is needed, and the one
previously prepared for this purpose has been removed.

## 4b. macOS in the v0.2.2 CI run (NESMDB-003)

Run [53227963225](https://github.com/uestraven/nesmdb/actions/runs/53227963225)
on `9537837` produced the most recent macOS evidence. Recorded as observed:

| Job | Outcome |
|---|---|
| `macos / native renderer` | **40 passed, 0 failed, 12 skipped** (39 s) |
| `macos-latest / py3.12` | **never allocated a hosted runner** |
| `macos-latest / py3.14` | **never allocated a hosted runner** |

The renderer job built `vgm2wav` through the default source-only retrieval
path and measured a **worst pitch error of 0.234 cents** — the same value
Windows and Linux measured in the same run. The 12 skips are the
librosa-dependent `TestCycleDistance` tests; that job installs `.[dev]`
without `[eval]`, so they skip by design.

**The two Python regression jobs produced no result.** GitHub's allocator
abandoned them with "The job was not acquired by Runner of type hosted even
after multiple attempts", attributed to macOS arm64 capacity. They are
neither passing nor failing, and are not represented as either. This is the
same allocation problem that affected every macOS job before run
53081663456; the renderer job got a runner in both of the last two runs, the
Python jobs in neither.

So macOS ARM64's standing is split, and is stated that way rather than
averaged:

* **Native renderer — qualified** by hardware (§1–§4) and by CI in runs
  53081663456 and 53227963225.
* **Python regression suite — qualified on hardware only** (§2). Its CI jobs
  have never completed. Retrying them needs nothing but runner availability;
  no code change is implicated.

## 5. Limitations and untested configurations

* **Truncated VGM crashes VGMPlay 0.40.8** (SIGSEGV). It is caught and raised
  as `RuntimeError`, but the message is uninformative. Whether Linux behaves
  the same was not checked. It is not fixed here, because the fix belongs in
  the pinned C source or in input validation, and both are outside this
  assignment's scope.
* ~~**The pinned VGMPlay 0.40.8 tarball contains a commercial game-music
  file.**~~ **Resolved.** The archive in fact contains *two* sample
  recordings, not one: `VGMPlay/XMasFiles/lemmings_012_tim7.vgm` (13638
  bytes) and `VGMPlay/XMasFiles/SWJ-SQRC01_1C_trimmed_optimized.vgz` (6408
  bytes) — and in fact **eight** assets in total once the `.dro`, `.CMF` and
  the two song-data `.h` files are counted. `build_vgm2wav.py` now excludes
  the whole `VGMPlay/XMasFiles/` directory *before the bytes are fetched*,
  via a partial sparse git fetch pinned to an immutable commit; the tarball
  path remains as an opt-in that excludes at extraction instead. The built
  binary is byte-identical across all three paths. See QUALIFICATION.md §4.
* **Live playback** (`vgmplay`, `PlayingThread`) is not built or qualified.
  VGMPlay's `CLOCK_MONOTONIC`/`CLOCK_REALTIME` macros still override the
  system values on macOS. Only `PlayingThread` uses them, and `vgm2wav` never
  calls it.
* **Only one macOS version and one CPU family:** macOS 26.7.4 on Apple M3 Pro.
  Intel Macs and older macOS releases were not tested. The x86_64 renderer
  was run under Rosetta 2 only, not on Intel hardware.
* **Homebrew GCC, Homebrew LLVM clang and a libao-enabled build** were not
  tested on macOS.
* **GitHub Actions macOS runners** were not exercised. The `renderer-macos`
  job would have failed before this fix. It remains `continue-on-error` until
  it has run there.
* **Free-threaded builds (3.13t/3.14t), PyPy and the real corpus** remain
  untested, as on Linux.
* **Code signing and Gatekeeper:** the renderer is built locally and is
  unsigned (ad-hoc linker signature only). A binary copied from another
  machine may be quarantined. This was not tested.
