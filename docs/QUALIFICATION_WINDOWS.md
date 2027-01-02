# Windows qualification (NESMDB-003)

Supplement to [`QUALIFICATION.md`](QUALIFICATION.md) (Linux) and
[`QUALIFICATION_MACOS.md`](QUALIFICATION_MACOS.md). Everything here ran
natively on Windows; WSL was not used. Code revision qualified:
`57603957efe7a7c868ddb195c1a625dc515013b8` on `modernize/windows11`, based on
`9f2207620fa3765b75972433b9e651fd9db5c9d2`. Later commits change only
documentation. All musical input is synthetic.

## 1. Test hosts

| | Local | Hosted |
|---|---|---|
| OS | Windows 11 Home, 10.0.26300, x64 | GitHub `windows-latest` |
| CPU | AMD Ryzen 7 7730U | GitHub runner |
| Python | 3.12.16, 3.13.18, 3.14.11 (python-build-standalone); 3.15 | 3.12, 3.13, 3.14 (`setup-python`) |
| Git | 2.55.0.windows.5 | runner default |
| Compiler | MSYS2 UCRT64 GCC 16.2.0, binutils 2.47, zlib 1.4, make 4.4.1; also w64devkit 2.12.1 (GCC 16.2.0) | MSYS2 UCRT64 |

The local host had no compiler. Both toolchains were unpacked into a user
directory; nothing was installed system-wide.

## 2. The eight original failures

Reproduced at the baseline on 3.12, 3.13 and 3.14 with the same eight test
names each time. Local counts were 552 passed, 63 skipped, 8 failed; CI had 555
and 60 because its runner has `make`, which three tests need.

| Tests in `test_renderer.py` | Error | Root cause | Kind |
|---|---|---|---|
| `test_nonzero_exit_is_reported`, `test_silent_success_without_output_is_reported`, `test_stderr_is_surfaced`, `test_paths_with_spaces_are_passed_intact`, `test_output_is_mono_float32`, `test_temporary_files_are_cleaned_up` | `WinError 193` | The fake renderer was a `#!` script, which Windows cannot start | test harness |
| `test_path_lookup_is_reachable` | `RendererNotFound` | The fake was called `vgm2wav`, with no extension; Windows looks programs up by extension | test harness |
| `test_non_executable_file_in_env_var_is_reported` | did not raise | `os.access(path, os.X_OK)` is true for every readable file on Windows, so unusable files were accepted | **package defect** |

The fake renderer is now started by a `.cmd` file on Windows. No assertion was
weakened and no failing test was skipped. The empty `PATH` suspected in
QUALIFICATION.md §8 was not a cause.

### Further package defects found

None of these was caught by the existing suite. Each now has a test.

| Defect | Fix |
|---|---|
| A renderer beside the package was looked up as `vgm2wav`, never `vgm2wav.exe` | look for `vgm2wav.exe` |
| Every render failed if `%TEMP%` had characters outside the ANSI code page | run the renderer in its temporary directory with bare file names |
| `*.vgm`, used throughout the README, reached the CLI unexpanded | expand `*` and `?` on Windows |
| `shutil.which` searches the current directory first, so a planted `vgm2wav.exe` could run | search `%PATH%` only |
| The build script linked `-lrt`, and looked for and installed `vgm2wav` without `.exe` | use the Makefile's `WINDOWS=1`; `.exe` names |

`test_temporary_files_are_cleaned_up` also inspected the shared temporary
directory, so it could fail when two suites ran at once. It now uses its own.

Tests that run only on Windows cover program lookup, wildcards and crash codes.
One test is skipped on Windows, `test_left_alone_elsewhere`: it needs a file
named `*.vgm`, which Windows forbids. `TestWildcards` has the Windows
counterpart.

## 3. Building `vgm2wav.exe`

1. Install [MSYS2](https://www.msys2.org/). In its shell:
   `pacman -S make mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-zlib`
2. In PowerShell, from a source checkout:

   ```powershell
   $env:PATH = "C:\msys64\ucrt64\bin;C:\msys64\usr\bin;$env:PATH"
   python scripts\build_vgm2wav.py --out-dir build\renderer
   $env:NESMDB_VGM2WAV = "$PWD\build\renderer\vgm2wav.exe"
   ```

Another MinGW-w64 distribution works if it supplies `gcc`, `make` (or
`mingw32-make`), `sh`, `mkdir` and a static zlib; give zlib's location in
`CFLAGS=-I...` and `LDFLAGS=-L...`. A missing tool is reported before anything
is fetched.

The pin is unchanged, `7e5808f659bef284a10cdaf7c420282c342f428e`, and the only
source patch is the `VGMEnd` one Linux also gets. zlib and the compiler
runtime are linked statically. What remains is `KERNEL32`, `WINMM` and the
Universal C Runtime, all part of Windows.

| Build | SHA-256 of `vgm2wav.exe` |
|---|---|
| UCRT64, local, two independent builds | `2901ddb5ac2056f5f19698c3d390eba90c194fbc1b944f006f4585dc09751d9f` |
| UCRT64, hosted CI, three jobs | the same |
| w64devkit 2.12.1, local | `d9bfd16429a6e47ab1f5ee4ebc289510aeeb6cbd4225917584661b6b07f405b4` |

The hash depends on the toolchain versions. MSYS2 is a rolling distribution, so
a later build may differ.

**MSVC was evaluated and rejected**, by inspection. At this revision
`vgm2wav.c` compiles out option parsing under `_MSC_VER`, so the
`--loop-count 1` this package passes would be taken for a file name, and the
bundled `zlib.lib` is i386 only. Both would need new source or dependencies.

### Source-only retrieval

On every build the script lists the object database and confirms that none of
the eight `VGMPlay/XMasFiles/` blobs is present. That was also checked
separately on a fetched copy. No release tarball was downloaded.

The same care is needed in a sparse, blobless checkout of this repository.
**`git archive` fetches excluded blobs even when given a path list.** During
this work it fetched `static/nlm_generated.mp3` into the local object database.
The file was never checked out, and the pack, which held only that object, was
deleted. Set `GIT_NO_LAZY_FETCH=1` once the checkout is complete: the same
command then fails instead of fetching.

## 4. Renderer accuracy

Measured with `scripts/qualify_renderer.py`. No threshold was changed.

| Property | Accepted | Windows | Linux, same CI run |
|---|---|---|---|
| Pitch: p1, p2, triangle; 4 timers; NTSC and PAL | under 2 cents | **0.234 cents** worst | 0.234 |
| Wait timing, all forms including 65535 | within 1 sample | -1, constant | -1, constant |
| Length against declared total | within 1 sample | -1 | -1 |
| Silence; all channels muted | exactly 0 | 0; 0 | 0; 0 |
| Solo channel against a single-channel stream | identical | identical | identical |
| Distinct outputs in 10 renders | 1 | 1 | 1 |
| Distance: ndr, ndf, nlm, rawsco | 0 | 0 | 0 |
| Distance: exprsco and midi | 3.394103 | 3.394103 | 3.394103 |
| Distance: seprsco and blndsco | 20.456526 | 20.456526 | 20.456526 |

The constant -1 is measured against a tone with no preceding wait, whose first
audible sample falls one sample later in the APU clock phase.

### Difference from Linux

27 of 28 fixtures render **bit-identically** on Windows and Linux, and both
Windows toolchains agree on all 28. The exception is the fixture with audible
noise. VGMPlay sets the noise register from `rand()` at reset
(`np_nes_dmc.c`), and C libraries return different sequences. In that fixture
2727 of 4850 samples differ, by up to 4284 of 32767; overall RMS is 8891
against 8953.

This is the whole difference. An experimental Windows build with glibc's
`rand()` algorithm substituted gives exactly the Linux digest
(`11700a830975124e...`) over all 28 fixtures. Noise is therefore deterministic
on each platform but not comparable sample by sample between them. The shipped
build keeps the platform's `rand()`, as Linux and macOS do.

## 5. Test results

| Configuration | Passed | Failed | Skipped |
|---|---|---|---|
| 3.12, 3.13, 3.14 with `[eval]` and renderer, local and hosted | 653 | 0 | 2 |
| 3.12, minimum dependencies, renderer, local | 641 | 0 | 14 |
| 3.15 (not declared), no `[eval]`, renderer, local | 641 | 0 | 14 |
| 3.13, no renderer, local | 586 | 0 | 69 |
| *Baseline, 3.12 to 3.14, no renderer* | *552* | *8* | *63* |

With everything installed the two skips are `test_left_alone_elsewhere` (§2)
and the opt-in check of the VGMPlay tarball, which is not downloaded. The
other 12 in the 14s need librosa. All 64 native rendering tests ran, with no
skips; `scripts/check_native_tests.py` enforces this in CI.

Hosted run
[53225748583](https://github.com/uestraven/nesmdb/actions/runs/53225748583):
all nine release-gate jobs passed, four of them Windows. The run as a whole is
marked failed because GitHub allocated no runner to the three informational
macOS jobs, which therefore never started.

Windows is now a release gate, with no `continue-on-error`.

## 6. Packaging

| Check | Result |
|---|---|
| Wheel (3.12, 3.13, 3.14), sdist, editable, `[eval]`; clean `pip` environments | pass |
| Import with `-W error` in each | pass |
| `nesmdb_convert` in each | pass |
| No renderer placed in any environment | confirmed |
| No renderer: conversions work, rendering reports `RendererNotFound` | pass |
| PowerShell, non-ASCII folder, `vgm2wav.exe` on `%PATH%`, `*.vgm` batch | pass |

The v0.2.2 wheel, built twice on Windows from an LF export with
`SOURCE_DATE_EPOCH=1767225600`, is
`5f7dcb63f322f5de799b81a86a66e24d8ee412bb9d0854ec01d8ab2ca09163f7`. A wheel built from an
ordinary Windows checkout has CRLF sources and so another hash. The sdist is
not reproducible, as on Linux.

## 7. Limitations

* **x64 only.** Windows on Arm and 32-bit Windows were not tested, nor was
  Windows 10.
* **VGMPlay does not validate truncated input.** Empty or garbage input is
  reported. A file cut inside the header can crash the renderer, which is
  raised as `RuntimeError` with the Windows status code. A file cut exactly
  after the header, or in mid-stream, exits normally with empty or shortened
  audio.
* **Running `vgm2wav.exe` by hand** on a path outside the ANSI code page fails.
  Rendering through `nesmdb` does not.
* **The executable is unsigned**, so SmartScreen may warn about a copy that was
  downloaded.
* **macOS was not re-run** for this revision; see §5. Its build steps are
  unchanged, and tests on Windows and Linux check its source patches and build
  command.
