# Qualification matrix

> **Update, v0.2.2.** Windows is now qualified, renderer included; see
> [QUALIFICATION_WINDOWS.md](QUALIFICATION_WINDOWS.md). The Windows
> statements in §7 and §8 below describe v0.2.1 and earlier and are kept as
> the record of that state. Figures not marked otherwise are from v0.2.1.

What was actually run, on what, with which results. Everything below was
executed on the machine described under [Test host](#test-host); claims that
were *not* tested are marked as such and listed under
[Untested](#untested-configurations).

Suite: **623 pytest tests**, synthetic fixtures only. No NES-MDB corpus file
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
| 3.12.16 | pass | pass | pass | **611 passed, 12 skipped** | pass | skips are librosa-only tests |
| 3.13.18 | pass | pass | pass | **611 passed, 12 skipped** | pass | skips are librosa-only tests |
| 3.14.8 | pass | pass | pass | **611 passed, 12 skipped** | pass | skips are librosa-only tests |
| 3.15.2 | pass | pass | pass | **611 passed, 12 skipped** | pass | **not a declared target**; core works, librosa unavailable |
| 3.11 and older | — | — | — | — | — | not supported (`python_requires = ">=3.12"`) |
| 2.7 | — | — | — | — | — | support deliberately removed |

With librosa present, the same wheel runs the whole suite with nothing
skipped:

| Python | numpy | librosa | Tests |
|---|---|---|---|
| 3.13.18 | 2.4.6 | 1.1.0 | **623 passed, 0 skipped** |
| 3.14.8 | 2.5.5 | 1.1.0 | **623 passed, 0 skipped** |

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
| | | **611 passed, 12 skipped** |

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
resolves correctly — numba 0.68.1 with numpy 2.5.5 — so no upper bound is
declared.

This has now been observed twice, the second time while replaying the CI
`linux` job with `uv`: 12 tests in `test_render_native.py::TestCycleDistance`
error out with `AttributeError: module 'numpy' has no attribute 'row_stack'`.
Installing the same extra with `pip`, which is what CI does, gives numpy 2.5.5
and numba 0.68.1 and all 623 tests pass. If you install with `uv`, pass
`--prerelease disallow` or pin `numpy<2.6`. The defect is in numba's
pre-release metadata, not in this package; it is recorded rather than worked
around, because pinning here would constrain every consumer for a third-party
pre-release's mistake.

---

## 3. Operating systems

| OS | Python package | Native renderer | How verified |
|---|---|---|---|
| **Linux** (primary) | **qualified** | **qualified** | full suite on 4 interpreters, wheel + sdist + editable, renderer built from source and rendering verified |
| macOS ARM64 | **qualified** (NESMDB-002 + hosted CI) | **qualified** (NESMDB-002 + hosted CI), after a build-script fix | macOS 26.7.4 / Apple M3 Pro / Apple clang 21, plus `macos / native renderer` in run 53081663456 (35 passed, 12 librosa skips). See [QUALIFICATION_MACOS.md](QUALIFICATION_MACOS.md). The PR #11 patches alone did **not** build |
| Windows 11 x64 | **qualified** (NESMDB-003, v0.2.2) | **qualified** (NESMDB-003, v0.2.2) | Windows 11 build 26300 and hosted CI, with a MinGW-w64 `vgm2wav.exe`; no WSL. See [QUALIFICATION_WINDOWS.md](QUALIFICATION_WINDOWS.md) |

Linux is the primary qualification platform, as required.

**See §8 for what CI has established.** As of run 53081663456 the gate jobs
pass and a hosted macOS ARM64 runner was finally allocated, so macOS is
qualified by CI as well as by hardware. The Windows jobs have failed in every
run up to v0.2.1; they were fixed in v0.2.2 and are now a release gate. The
`other-platforms` and `renderer-macos` jobs, both macOS, are marked
`continue-on-error` and are informational only, so neither gates a release.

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
| Apple clang 21 (macOS arm64; x86_64 under Rosetta 2, not Intel hardware) | `gnu11` or default (gnu17) | applied or not | **links, renders correctly**; see [QUALIFICATION_MACOS.md](QUALIFICATION_MACOS.md) |
| MinGW-w64 GCC 16.2 (Windows x64, two distributions) | `-std=gnu11` | applied | **links, renders correctly**; see [QUALIFICATION_WINDOWS.md](QUALIFICATION_WINDOWS.md) |
| MSVC | — | — | not usable for this revision; see [QUALIFICATION_WINDOWS.md](QUALIFICATION_WINDOWS.md) §3 |

So the original renderer version **can** still be built reproducibly, with
two documented one-line patches and a pinned C standard. No replacement
renderer was introduced, and therefore none needed separate acoustic
qualification.

### Source-only retrieval

VGMPlay 0.40.8 carries a directory of sample music, `VGMPlay/XMasFiles/`,
none of which is needed to compile `vgm2wav`:

| Member | Size | Format |
|---|---|---|
| `SWJ-SQRC01_1C.h` | 38 897 | song data as a C array |
| `SWJ-SQRC01_1C_trimmed_optimized.vgz` | 6 408 | VGM, gzipped |
| `WEWISH.CMF` | 8 773 | Creative Music File |
| `XMasBonus.h` | 219 861 | song data as a C array |
| `clyde1_1.dro` | 7 667 | DOSBox OPL capture |
| `lem_xmas_001_jb.dro` | 12 544 | DOSBox OPL capture |
| `lemmings_012_tim7.vgm` | 13 638 | VGM |
| `rudolph.dro` | 5 201 | DOSBox OPL capture |

Exclusion is **by directory, before the bytes are fetched**. Two of the eight
are `.h` files holding song data as C arrays, which no extension list would
reliably catch — so matching on the directory is both simpler and safer.

The default retrieval is a partial, sparse `git fetch` pinned to the
immutable commit `7e5808f659bef284a10cdaf7c420282c342f428e` (the commit the
`0.40.8` tag names; a tag is a mutable reference, a commit id is the
content). `--filter=blob:none` defers blob transfer and the sparse-checkout
excludes `/VGMPlay/XMasFiles/`, so those blobs are never requested.

Three safeguards make that enforceable rather than merely intended:

1. **Fail before fetching.** `git` must be present and at least **2.22.0**,
   checked before `git init`, so a missing or too-old git costs no network
   traffic at all and cannot degrade into a full transfer. Below the floor the
   build refuses and points at `--src-tree` / `--source`.
2. **Verification that cannot lazy-fetch.** The check enumerates the local
   object store (`cat-file --batch-all-objects`) and asserts the excluded ids
   are *absent*. It never looks an excluded object up by name, which on a
   partial clone would fetch the very bytes being tested for.
   `GIT_NO_LAZY_FETCH=1` is also set, but only as a second line of defence —
   it exists from git 2.36 and is silently ignored below that, so the
   verification deliberately does not depend on it.
3. **Sparse rules written before the fetch**, to `.git/info/sparse-checkout`
   rather than via `git sparse-checkout set --no-cone`. The low-level
   mechanism behaves identically and works on every git with partial clone,
   whereas `--no-cone` needs 2.35 and would exclude Ubuntu 22.04 LTS
   (git 2.34.1).

The script then reports what it proved:

```
Checked out immutable commit 7e5808f659bef284a10cdaf7c420282c342f428e
Never fetched 8 excluded object(s):
  972d3ed199bc VGMPlay/XMasFiles/SWJ-SQRC01_1C.h
  97fc202ac3b8 VGMPlay/XMasFiles/SWJ-SQRC01_1C_trimmed_optimized.vgz
  6e6ebc6fb678 VGMPlay/XMasFiles/WEWISH.CMF
  1fa9472d0127 VGMPlay/XMasFiles/XMasBonus.h
  7e3ab4d97584 VGMPlay/XMasFiles/clyde1_1.dro
  1e1e432e1b24 VGMPlay/XMasFiles/lem_xmas_001_jb.dro
  79da3eceb25e VGMPlay/XMasFiles/lemmings_012_tim7.vgm
  46ca1b8e758b VGMPlay/XMasFiles/rudolph.dro
```

`--source PATH` builds from a release archive **you already hold**. The
script has no archive download path at all — `urllib` is not imported and
`VGMPLAY_URL` is retained for provenance only — because a tarball is one
opaque stream whose recordings would have to be transferred before anything
could exclude them. A `--source` that does not exist is refused with exit
code 2. Members under `VGMPlay/XMasFiles/` are dropped at extraction and
never written to disk, and the archive is checksum-verified.

Stated plainly rather than glossed: **only the default git path avoids
transferring the bytes at all.** The `--source` path avoids *writing* them,
which is why it is restricted to archives already in the caller's possession.

#### Nonconformance recorded during NESMDB-003

One breach of the source-only rule occurred and is recorded rather than
quietly fixed. **`git archive` against a sparse, blobless checkout fetches
excluded blobs even when given a path list.** During the Windows work it
pulled `static/nlm_generated.mp3` into the local object database. Reported
remediation: the file was never checked out, and the pack holding it — which
contained only that object — was deleted; setting `GIT_NO_LAZY_FETCH=1` after
checkout makes the same command fail instead of fetching.

That account comes from the Windows qualification
([QUALIFICATION_WINDOWS.md](QUALIFICATION_WINDOWS.md) §3) and **was not
re-verified by this integration**: reproducing it would mean running the
command the integration brief forbids. The brief now prohibits `git archive`
against a partial clone outright.

The eight `VGMPlay/XMasFiles/` blobs were re-checked during integration and
remain absent from every partial clone used here.

#### Renderer parity after the correction

| Retrieval path | `vgm2wav` sha256 |
|---|---|
| tarball, before any exclusion | `0c48aa369de75b43266626bff9b8ee79108765a4314202cce3cdff2c986fcdc2` |
| tarball, excluded at extraction | `0c48aa369de75b43266626bff9b8ee79108765a4314202cce3cdff2c986fcdc2` |
| **sparse git, excluded before fetch** | `0c48aa369de75b43266626bff9b8ee79108765a4314202cce3cdff2c986fcdc2` |

All three byte-identical. Rendered output compared sample-for-sample across
five fixtures (NTSC melody, simple melody, all-channel simplified, PAL,
digital silence): `max|a-b| = 0.0` in every case.

`tests/test_build_script.py::TestRetrievalSafeguards` covers the version gate
(including that the floor admits Ubuntu 22.04's git 2.34.1 and sits below the
`GIT_NO_LAZY_FETCH` version), that the verification never pipes an object id
to git, that the script contains no download path, and the ordering of
sparse-rule setup relative to the fetch.
`tests/test_build_script.py::TestSourceOnlyRetrieval` covers
directory matching with and without an archive prefix, that it does not
overreach, that every one of the eight assets is excluded, the sparse
pattern set, that the pin is a commit id rather than a tag, the tarball
filter, that the filter still refuses path traversal, the cleanup path, the
failure assertion, and — with `$NESMDB_VGMPLAY_TARBALL` set — that the real
archive contains exactly these eight files and no others.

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

### Artifact checksums (v0.2.1)

| Artifact | SHA-256 |
|---|---|
| `nesmdb-0.2.1-py3-none-any.whl` (contribution revision `32f0728`) | `7c73827cfb38c7b291836d9f54cfaaef62aea7364a80b270090a132dd08b53f5` |
| `nesmdb-0.2.1.tar.gz` (contribution revision `32f0728`) | `6fe199b40c00ffd2d4e5fe0fdc318d74e1dd502f9b595f0a3c4226d57566d630` |
| `nesmdb-0.2.1-py3-none-any.whl` (at the `v0.2.1` tag) | `3f60ee292c7075c365ea1b9209a3c30f8059242317a3055db4d20c0a6224274d` |
| `vgm2wav` (VGMPlay 0.40.8, GCC 7.3.1, `-std=gnu11`) | `0c48aa369de75b43266626bff9b8ee79108765a4314202cce3cdff2c986fcdc2` |

Each wheel hash is labelled with the revision it was built from, because
`README.md` is embedded in wheel metadata: any documentation-only commit that
touches the README changes the wheel hash while leaving the `nesmdb/` payload
untouched. For a given revision the hash is reproducible (below); across
revisions it is not expected to be stable.

Reproducibility, stated exactly:

The wheels differ only because `README.md` is embedded in wheel metadata and
the contribution branch restates the platform scope and the Python 3.15
qualification there. The `nesmdb/` payload is byte-for-byte identical to
v0.2.1; against v0.2.0 the only difference in the whole package is the
`__version__` string.

* **The wheel is reproducible** from the tagged tree with
  `SOURCE_DATE_EPOCH=1767225600` (two independent builds agree). Without a
  fixed epoch, zip entry timestamps vary and the hash does not reproduce — so
  that variable is part of the recorded figure, not an aside.
* **The sdist is not reproducible**, even with a fixed epoch: setuptools does
  not apply `SOURCE_DATE_EPOCH` to the gzip header, so two builds of the same
  tree differ. Its hash is recorded in the `v0.2.1` tag annotation for the
  one published artifact, and is not claimed to be derivable from the tree.
  (The sdist also ships `docs/`, so it could not contain its own checksum in
  any case.)
* **The renderer hash is identical across all three retrieval paths** — see
  §4 — and depends on the compiler, so it reproduces only with GCC 7.3.1 and
  `-std=gnu11` on this host.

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
* **Mainline Clang** for the renderer — not executed. Apple clang 21 was
  (see QUALIFICATION_MACOS.md) and defaults to gnu17, so it needed no pin;
  whether a mainline Clang defaults to C23 was not established here.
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
* ~~**The macOS CI jobs**~~ — resolved. A hosted ARM64 runner was allocated in
  run 53081663456 and the native renderer job passed (35 passed, 12 librosa
  skips). Intel macOS hardware remains untested.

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

### Run 53079473344 — checkout assertion, fixed

A later run failed **all ten jobs** at *Assert the checkout carries no musical
assets*. The cause was in this workflow, not the package: the step's comment
asserted that the repository contains no musical assets, and it does —
`static/nlm_generated.mp3`, the original author's 835 KB NLM demonstration
clip, tracked since upstream.

`filter: blob:none` alone could never have prevented it. The filter defers
blob transfer on the initial fetch; `actions/checkout` then checks out the
whole tree, lazily fetching every blob it materialises. Excluding a path
requires sparse rules as well:

```yaml
filter: blob:none
sparse-checkout: |
  /*
  !/static/nlm_generated.mp3
sparse-checkout-cone-mode: false
```

The sparse rules keep the file out of the working tree; the filter keeps its
bytes off the wire. Cone mode cannot express "everything except one file".

The asset remains tracked and unchanged. Nothing in CI references `static/`,
and `MANIFEST.in` already prunes it from the sdist, so the four README figures
ship exactly as before.

Replayed locally against the fixed revision with the same rules: `static/`
materialises only the four PNGs, every file the jobs need is present, and the
assertion step's exact shell reports *checkout contains no musical assets*.
The same shell against the full tree still finds the mp3 — the failure the run
reported.

### Run 53081663456 — green, and the first macOS evidence from CI

Run [53081663456](https://github.com/uestraven/nesmdb/actions/runs/53081663456)
on commit `f8e817e` concluded **Success**.

| Job | Result |
|---|---|
| `linux / py3.12`, `py3.13`, `py3.14` | pass (gate) |
| `linux / py3.12 / minimum dependencies` | pass (gate) |
| `sdist / wheel / editable` | pass (gate) |
| `macos / native renderer` | **pass — 35 passed, 12 skipped** (informational) |
| `macos-latest / py3.12`, `py3.14` | pass (informational) |
| `windows-latest / py3.12`, `py3.14` | **fail, exit code 1** (informational) |

Eight of ten jobs passed. The run is green because the two Windows failures
are `continue-on-error` and therefore cannot gate it — which is the disposition
recorded below, working as intended, not a claim that Windows passed.

Two things this run settled:

* **The checkout assertion is fixed.** All ten jobs previously failed at that
  step in run 53079473344; none did here.
* **A hosted macOS ARM64 runner was finally allocated.** Every earlier attempt
  was abandoned by GitHub's allocator. The `macos / native renderer` job built
  `vgm2wav` through the default source-only retrieval path and ran
  `tests/test_render_native.py`: 35 passed, 12 skipped. The 12 skips are the
  librosa-dependent `TestCycleDistance` tests — that job installs `.[dev]`
  without `[eval]`, so they skip by design. macOS is therefore now qualified by
  CI as well as by hardware, and the targeted verification that was
  outstanding is closed. See
  [QUALIFICATION_MACOS.md](QUALIFICATION_MACOS.md) §4a.

### Run 53227963225 — v0.2.2, Windows promoted to a gate

Run [53227963225](https://github.com/uestraven/nesmdb/actions/runs/53227963225)
on `modernize/windows11` at `9537837`, the accepted v0.2.2 revision.

| Job group | Observed |
|---|---|
| `windows` — 3.12 / 3.13 / 3.14 with `[eval]` | **653 passed, 0 failed, 2 skipped** each |
| `linux` — 3.12 / 3.13 / 3.14 with `[eval]` | **638 passed, 0 failed, 17 skipped** each |
| `windows / sdist / wheel / editable / minimum dependencies` | ran (1m 37s) |
| `linux / py3.12 / minimum dependencies` | ran (21s) |
| `sdist / wheel / editable` | ran (53s) |
| `macos / native renderer` (informational) | **40 passed, 0 failed, 12 skipped** (39s) |
| `macos-latest / py3.12`, `py3.14` (informational) | **never allocated a runner** |

All 64 native rendering tests passed in each full Windows and Linux
configuration, all three Windows renderer builds reproduced the accepted
`vgm2wav.exe` SHA-256, and the macOS renderer's worst pitch error was
**0.234 cents** — the same figure Windows and Linux measured.

**Stated as observed, not as a summary:** the run's own conclusion is
**Failure**, not success. Three error annotations explain it — the two macOS
runner-allocation failures and a CI-level internal server error (correlation
id `a5d2ce4b-17ac-43d9-8171-43fcc3af9b7c`). The nine release-gate jobs'
*results* are as tabulated above, taken from their test notices; the run page
does not expose a per-job conclusion for each, so "all nine gates passed" is
reported here on the strength of those notices and the absence of any failure
annotation against them, not on a per-job conclusion this work could read.
The two macOS Python jobs are recorded as **unallocated**, which is neither a
pass nor a failure and is not represented as either.

Two Node.js 20 deprecation warnings were also raised, against `actions/cache@v4`
and `actions/upload-artifact@v4`. Those two actions were deliberately left at
v4 — the review asked only for `checkout` and `setup-python` — and the warnings
do not affect any result.

### Disposition

**Current disposition (v0.2.2).** Windows 11 x64 is qualified and is a
mandatory release gate; Linux remains the primary platform; macOS ARM64's
native renderer is qualified, while its two Python regression jobs remain
unallocated by GitHub and are therefore informational. Nine jobs gate a
release. No failure is masked by `continue-on-error`: the only jobs still
carrying it are the macOS ones, whose limitation is runner allocation, and
they are reported as unallocated rather than as passing.

**Superseded — the v0.2.1-era disposition, kept for the record.** At v0.2.1,
Windows qualification was deferred by decision and no remediation was
attempted. The consequences then were:

* `other-platforms` (macOS and Windows) and `renderer-macos` carry
  `continue-on-error: true`, and the Windows test step does too. They are
  **informational and cannot gate a release**.
* `linux` (3.12 / 3.13 / 3.14), `floor` and `packaging` remain the release
  gates. A red release build means one of those failed.
* v0.2.1 was a **Linux and macOS ARM64** release candidate; Windows was
  neither qualified nor claimed there, having failed in three runs (the
  modernize/python3 run at `c59e23b`, and runs 53064953857 and 53081663456)
  with exit code 1. **NESMDB-003 fixed this in v0.2.2**; see §3 and
  [QUALIFICATION_WINDOWS.md](QUALIFICATION_WINDOWS.md).
* macOS is qualified by hardware **and**, as of run 53081663456, by hosted CI.
* The two suspected causes remain unconfirmed because the job log was never
  read. That is stated as unknown, not inferred.
