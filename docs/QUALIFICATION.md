# Qualification matrix

What was actually run, on what, with which results. Everything below was
executed on the machine described under [Test host](#test-host); claims that
were *not* tested are marked as such and listed under
[Untested](#untested-configurations).

Suite: **511 pytest tests**, synthetic fixtures only. No NES-MDB corpus file
and no third-party musical recording is written to disk or used at any point.

One precision, added after NESMDB-002: the *pinned VGMPlay source archive*
contains two sample recordings (`VGMPlay/XMasFiles/lemmings_012_tim7.vgm`,
`SWJ-SQRC01_1C_trimmed_optimized.vgz`). They travel inside the archive, which
is checksum-verified as a whole, but `scripts/build_vgm2wav.py` drops them
during extraction, so they never reach the filesystem and the build asserts
as much afterwards. See §4.
62 of those tests compare the rewritten VGM writers byte for byte against a
literal transcription of the Python 2 algorithm, so "output unchanged" is
measured rather than assumed.

---

## 1. Python versions

Installed from the built wheel into a clean virtual environment, with the
latest release of every dependency, and run against a locally built
VGMPlay 0.40.8 renderer.

| Python | Install | Import | `nesmdb_convert` | Tests | Native render | Notes |
|---|---|---|---|---|---|---|
| 3.12.16 | pass | pass | pass | **499 passed, 12 skipped** | pass | skips are librosa-only tests |
| 3.13.18 | pass | pass | pass | **499 passed, 12 skipped** | pass | skips are librosa-only tests |
| 3.14.8 | pass | pass | pass | **499 passed, 12 skipped** | pass | skips are librosa-only tests |
| 3.15.2 | pass | pass | pass | **499 passed, 12 skipped** | pass | **not a declared target**; core works, librosa unavailable |
| 3.11 and older | — | — | — | — | — | not supported (`python_requires = ">=3.12"`) |
| 2.7 | — | — | — | — | — | support deliberately removed |

With librosa present, the same wheel runs the whole suite with nothing
skipped:

| Python | numpy | librosa | Tests |
|---|---|---|---|
| 3.13.18 | 2.4.6 | 1.1.0 | **511 passed, 0 skipped** |
| 3.14.8 | 2.5.5 | 1.1.0 | **511 passed, 0 skipped** |

Importing `nesmdb`, `nesmdb.vgm`, `nesmdb.score`, `nesmdb.serialize` and
`nesmdb.renderer` under `-W error::DeprecationWarning -W error::SyntaxWarning`
is clean on all four interpreters.

### Python 3.15

3.15.2 is not a declared target but was assessed because it is installed
here. The package installs, imports and passes the full core suite. The only
gap is the optional `[eval]` extra: `librosa` requires `numba`, and
`numba 0.68.1` does not build or ship wheels for 3.15
(`RuntimeError: Cannot install on Python version 3.15.2; only versions
>=3.10,<3.15 are supported`). `nesmdb.cycle.vgm_dist` is therefore
unavailable on 3.15; everything else works. This is the reason librosa is an
optional extra rather than a hard dependency.

---

## 2. Dependencies

### Floors (the declared lower bounds, pinned exactly)

Python 3.12.16, `pip install --no-deps` of the wheel on top of exact pins:

| Package | Pinned | Result |
|---|---|---|
| numpy | 1.26.4 | |
| scipy | 1.11.4 | |
| pretty_midi | 0.2.11 | |
| tqdm | 4.67.1 | |
| | | **499 passed, 12 skipped** |

This job exists so the bounds in `pyproject.toml` are tested rather than
asserted. It is reproduced in CI as the `floor` job.

### Ceilings (latest available)

| Package | Version | Result | Notes |
|---|---|---|---|
| numpy | 2.6.0 | pass | NEP 50 promotion handled; see MIGRATION.md §2.1 |
| scipy | 1.18.1 | pass | `stats.mode(keepdims=True)`; see MIGRATION.md §2.2 |
| pretty_midi | 0.2.11.post0 | pass | |
| tqdm | 4.70.2 | pass | |
| librosa | 1.1.0 (3.13+), 1.0.1 (3.12) | pass | `melspectrogram(y=...)`; librosa 1.1 requires Python >= 3.13 |
| pytest | 9.2.0 | pass | |

**No upper bounds are declared.** Each incompatibility encountered was fixed
in the source rather than pinned around.

### Justification for the floors

| Bound | Reason |
|---|---|
| `numpy>=1.26` | oldest NumPy with Python 3.12 wheels |
| `scipy>=1.11` | oldest SciPy with Python 3.12 wheels. (`stats.mode` has accepted `keepdims` since 1.9, so the API requirement is weaker than the wheel requirement.) |
| `pretty_midi>=0.2.11` | 0.2.9 and 0.2.10 `import pkg_resources` at module scope, which is absent from a default Python 3.12+ environment. Verified: both fail with `ModuleNotFoundError: No module named 'pkg_resources'`; 0.2.11 imports cleanly |
| `tqdm>=4.67` | 4.60 and 4.66 call `datetime.utcfromtimestamp()`, deprecated in Python 3.12. Verified: both emit `DeprecationWarning` during CLI runs; 4.67.0 does not |
| `librosa>=0.10` | first release with the keyword-only `melspectrogram(y=...)` signature |

### Dependencies removed

| Package | Why |
|---|---|
| `Pillow` | required only by the unused `from scipy.misc import imsave` import |
| `nose` | does not run on Python 3.10+; replaced by pytest |
| `six` | added by PR #11 and never imported |

### A resolver caveat worth recording

Installing `librosa` with `uv pip` into an environment that already pins
`numpy==2.6.0` selects the pre-release `numba 0.63.0b1`, whose metadata does
not exclude NumPy 2.6. The result imports but fails at first use:

```
AttributeError: module 'numpy' has no attribute 'row_stack'
```

(`np.row_stack` was removed in NumPy 2.5.) Plain `pip install '.[eval]'`
resolves correctly — numba 0.68.1 with numpy 2.5.5, verified working — so no
upper bound is declared. If you hit this, use `--prerelease disallow` or pin
`numpy<2.6`. The defect is in numba's pre-release metadata, not in nesmdb.

---

## 3. Operating systems

| OS | Python package | Native renderer | How verified |
|---|---|---|---|
| **Linux** (primary) | **qualified** | **qualified** | full suite on 4 interpreters, wheel + sdist + editable, renderer built from source and rendering verified |
| macOS | **qualified** (NESMDB-002) | **qualified** (NESMDB-002), after a build-script fix | macOS 26.7.4, Apple M3 Pro, Apple clang 21; see [QUALIFICATION_MACOS.md](QUALIFICATION_MACOS.md). The PR #11 patches alone did **not** build |
| Windows | *not tested here* | **not supported** | CI job defined (`other-platforms`) for the Python package. Windows portability was *addressed* (temporary-file handling, `shutil.which`, argument-list subprocess calls) but not executed |

Linux is the primary qualification platform, as required.

**CI has since run, and it changes this picture — see §8.** The Windows jobs
executed and **failed**; the macOS jobs were never assigned a runner. macOS is
qualified by the NESMDB-002 work on real hardware, not by CI. Windows is
*known failing*, not merely untested.

**Python compatibility and renderer availability are independent.** A
missing or unbuildable renderer affects only `vgm_to_wav` and
`nesmdb.cycle.vgm_dist`; import, every format conversion, MIDI import/export,
the text representation and the whole CLI work without it. This is asserted
by `tests/test_renderer.py::TestImportIsAlwaysPossible`, which runs a
subprocess with an empty `$PATH` and no renderer environment variables.

---

## 4. Native renderer

Built from VGMPlay **0.40.8**, pinned by tag and verified against SHA-256
`769a8d50154473fe3319136de61272a6faa9f1a5348eba9bb52ae41f679b552e`.

| Toolchain | C standard | `VGMEnd` patch | Result |
|---|---|---|---|
| GCC 7.3.1 | default (gnu11-era) | not needed | **links, renders correctly** |
| GCC 7.3.1 | `-std=gnu11` | applied | **links, renders correctly** (the shipped default) |
| GCC 16.x | compiler default (C23) | n/a | fails: `'bool' cannot be defined via 'typedef'` |
| GCC 16.x | `-std=gnu11` | **not** applied | fails: `multiple definition of 'VGMEnd'` |
| GCC 16.x | `-std=gnu11` | applied | **links, renders correctly** |
| Clang | — | — | *not tested* |
| Apple clang 21 (macOS, arm64 and x86_64) | `gnu11` or default (gnu17) | applied or not | **links, renders correctly**; see [QUALIFICATION_MACOS.md](QUALIFICATION_MACOS.md) |
| Windows / MSVC or MinGW | — | — | *not tested; not supported* |

So the original renderer version **can** still be built reproducibly, with
two documented one-line patches and a pinned C standard. No replacement
renderer was introduced, and therefore none needed separate acoustic
qualification.

### Source-only retrieval

The pinned archive carries two sample recordings that are not needed to
compile anything:

| Member | Size |
|---|---|
| `VGMPlay/XMasFiles/lemmings_012_tim7.vgm` | 13638 bytes |
| `VGMPlay/XMasFiles/SWJ-SQRC01_1C_trimmed_optimized.vgz` | 6408 bytes |

`scripts/build_vgm2wav.py` drops them in its `tarfile` extraction filter (and
deletes them after a `--git-rev` clone), then asserts that no musical
material reached the source tree. Verified: the build logs
`Skipped bundled musical material: ...` naming both, and the resulting binary
is **byte-identical** (`sha256 0c48aa36…`) to one built before the exclusion
was added, rendering bit-identical audio — so the renderer is unaffected.

`tests/test_build_script.py::TestSourceOnlyRetrieval` covers the filter, the
clone path, the failure assertion, and — when `$NESMDB_VGMPLAY_TARBALL`
points at the real archive — that it contains exactly these two files and no
others, so a future pin cannot acquire more unnoticed.

### Rendering verified

With the GCC 7.3.1 build, on a synthetic four-note NTSC fixture:

* output is mono `float32` at 44100 Hz, within `[-1, 1]`
* sample count matches the VGM's declared total (±1 at the tail)
* rendering is deterministic across repeated runs
* a silent VGM renders as exact digital silence
* muting pulse 1 with `vgm_simplify(nop1=True)` silences the output
* a sustained A4 (timer 253) peaks at **440 Hz** in the FFT
  (`435 < peak < 445`)
* a VGM round-tripped through NDR renders byte-identically

### Round-trip fidelity (log-Mel distance, librosa)

Measured on the same fixture, via `nesmdb.cycle.vgm_cycle` + `vgm_dist`:

| Representation | Distance | Interpretation |
|---|---|---|
| `ndr` | **0.000000** | lossless |
| `ndf` | **0.000000** | lossless |
| `nlm` | **0.000000** | lossless for this fixture |
| `rawsco` | **0.000000** | lossless for material it can represent (constant volume, no sweep, no envelope) |
| `exprsco` @ 24 fps | 3.394103 | quantisation only |
| `midi` @ 24 fps | 3.394103 | **identical to exprsco** — MIDI is an exact container |
| `seprsco` @ 24 fps | 20.456526 | velocity and timbre discarded |
| `blndsco` @ 24 fps | 20.456526 | **identical to seprsco** — only one voice sounds, so blending costs nothing further |

These are the properties the upstream suite's numeric bands were
approximating; see MIGRATION.md §7.

---

## 5. Installation modes

| Mode | Command | Result |
|---|---|---|
| wheel | `pip install dist/nesmdb-0.2.1-py3-none-any.whl` | pass, on 3.12 / 3.13 / 3.14 / 3.15 |
| sdist | `pip install dist/nesmdb-0.2.1.tar.gz` | pass (3.13), with full dependency resolution |
| editable | `pip install -e '.[dev]'` | pass (3.12) |
| extras | `pip install './nesmdb-py3[eval,dev]'` | pass (3.13) — resolves numpy 2.5.5, librosa 1.1.0, numba 0.68.1, pytest 9.2.0 |
| build | `python -m build` | pass — produces both artifacts |

Wheel contents were asserted to contain no `tests/`, no `.vgm`, `.mp3`,
`.wav` or `.mid` files, and 26 files in total. The sdist additionally ships
`tests/`, `scripts/`, `docs/` and `NOTICE`.

**No native source is fetched during installation.** Verified by inspecting
every install mode above: nothing under `/tmp/build_vgmplay` (the path the
original `setup.py` used) and no `vgm2wav` binary inside any installed
environment. Asserted in CI by the `packaging` job.

---

## 6. Test host

| | |
|---|---|
| OS | Amazon Linux 2, kernel 5.10.276 (x86_64) |
| glibc | 2.26 (system); 2.39 via Homebrew, used by the test interpreters |
| Compilers | GCC 7.3.1 (system), GCC 16.x (Homebrew) |
| Python | 3.12.16, 3.13.18, 3.14.8, 3.15.2 (Homebrew builds) |
| Installers | `pip` 26.3.1, `uv` |

A host-specific note, in case it is reproduced elsewhere: the system glibc
(2.26) is older than the `manylinux_2_28` floor that current NumPy, SciPy,
`soxr` and `numba` wheels require, so interpreters linked against it cannot
install those wheels and fall back to source builds that fail against
GCC 7.3.1 (`NumPy requires GCC >= 10.3`). The Homebrew interpreters, which
link a newer glibc, are unaffected. This is a property of the host, not of
the package, and does not arise on any distribution from 2019 onward.

---

## 7. Untested configurations

Reported explicitly rather than implied:

* **macOS** — qualified separately under NESMDB-002, on arm64 only; see
  [QUALIFICATION_MACOS.md](QUALIFICATION_MACOS.md) §5 for what remains
  untested there.
* **Windows** — not executed. The renderer is not supported there at all;
  use WSL or supply a prebuilt `vgm2wav.exe` via `$NESMDB_VGM2WAV`.
* **Non-x86_64 architectures** — Linux aarch64 not executed. macOS arm64
  was qualified under NESMDB-002.
* **Clang** for the renderer — not executed. Clang 18+ defaults to C23, so
  the same `-std=gnu11` pin should apply, but this was not confirmed.
* **PyPy and other implementations** — not executed.
* **Free-threaded CPython** (`3.13t`, `3.14t`) — not executed. Nothing in
  the package holds global mutable state except the renderer override, so no
  problem is anticipated, but none was looked for.
* **The real NES-MDB corpus** — deliberately not downloaded. Every
  conversion path is qualified against synthetic fixtures only, so
  corpus-specific byte lengths and distance magnitudes from the upstream
  suite are not reproduced (MIGRATION.md §7 explains what replaced them).
* **Legacy pickles produced by an actual Python 2.7 interpreter** — the
  compatibility fixtures are assembled opcode by opcode from the protocol-2
  specification (`tests/legacy_pickle.py`) and verified to use
  `SHORT_BINSTRING`/`BINSTRING`, but no Python 2.7 interpreter was available
  to cross-check against.
* **Windows, at all** — see §8. The `other-platforms` jobs failed; the cause
  is not yet established from the logs.
* **The macOS CI jobs** — defined, triggered, but never assigned a hosted
  runner, so they have produced no result. macOS evidence comes from
  NESMDB-002 hardware runs instead.

---

## 8. Continuous integration results

The workflow has now run on GitHub Actions for `uestraven/nesmdb`. Three runs
exist, **all concluding `failure`**:

| Run | Branch | Commit | Conclusion |
|---|---|---|---|
| [53064953857](https://github.com/uestraven/nesmdb/actions/runs/53064953857) | `qualify/macos-nesmdb-002` | `378328b` | failure |
| [53056733706](https://github.com/uestraven/nesmdb/actions/runs/53056733706) | `qualify/macos-nesmdb-002` | `c59e23b` | failure |
| (run 1) | `modernize/python3` | `c59e23b` | failure |

Per-job, for the most recent run:

| Job | Result |
|---|---|
| `linux / py3.12`, `py3.13`, `py3.14` | no failure annotation (deprecation notice only) |
| `linux / py3.12 / minimum dependencies` | no failure annotation |
| `sdist / wheel / editable` | no failure annotation |
| `windows-latest / py3.12` | **failure** — `Process completed with exit code 1` |
| `windows-latest / py3.14` | **failure** — `Process completed with exit code 1` |
| `macos-latest / py3.12`, `py3.14` | **never ran** — "The job was not acquired by Runner of type hosted even after multiple attempts" |
| `macos / native renderer` | **never ran** — same runner-acquisition message |

Two conclusions follow, and both are recorded rather than smoothed over:

1. **Windows is known failing, not untested.** Run 1 on `modernize/python3`
   at `c59e23b` failed too, so this predates the NESMDB-002 work and is
   carried over from NESMDB-001. The job log has not been read — the
   unauthenticated GitHub API is rate-limited from this host and `gh` is not
   authenticated here — so the cause is not yet established. Two constructs
   in the suite are Windows-hostile by inspection and are the leading
   candidates:
   * `tests/test_renderer.py::make_fake_renderer` writes a `#!`-prefixed
     script with no extension and marks it executable. Windows has no shebang
     handling, and `os.access(path, os.X_OK)` is true for any readable file
     there, so discovery would succeed and the subsequent `subprocess.run`
     would fail. This affects the renderer tests that actually invoke the
     stub, not the pure discovery ones.
   * `tests/test_renderer.py` and `tests/test_cli.py` set `PATH` to the empty
     string, which on Windows can prevent a spawned interpreter from loading
     its DLLs.

   Neither is a library defect; both are test-harness assumptions. Until the
   log confirms the cause, **no Windows claim should be made in either
   direction beyond "CI fails"**.

2. **macOS CI has produced no evidence at all.** The jobs were queued and
   abandoned by GitHub's runner allocation, not executed. The macOS
   qualification in [QUALIFICATION_MACOS.md](QUALIFICATION_MACOS.md) rests
   entirely on hardware runs, which is stated there; the `renderer-macos`
   job remains `continue-on-error`, so it cannot turn the run red either way.

The workflow definition itself is therefore partially exercised: the Linux
and packaging jobs are real evidence, the Windows jobs are real failures, and
the macOS jobs are vacuous.
