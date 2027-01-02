# Assessment of the historical modernization proposals

Baseline: upstream `master` at commit
[`7cef4858ddfc1cd986583e6083f138800cbcf0cd`](https://github.com/chrisdonahue/nesmdb/commit/7cef4858ddfc1cd986583e6083f138800cbcf0cd)
("Update README.md", 2024-12-22).

Each proposal below was fetched as a git ref (`pull/N/head`), diffed against
its merge base, and — where it claimed working behaviour — executed on
Python 3.12 against a synthetic VGM to check the claim rather than take it
on trust.

| | Proposal | Author | State | Scope | Verdict |
|---|---|---|---|---|---|
| [#5](https://github.com/chrisdonahue/nesmdb/issues/5) | Python3 support | chrisdonahue | open issue | problem statement | **Accurate**; used as the work list |
| [#7](https://github.com/chrisdonahue/nesmdb/pull/7) | Modernize Python 2 code | cclauss | closed by author, 2019-11-24 | syntax only | **Partially reused** (direction, not the code) |
| [#9](https://github.com/chrisdonahue/nesmdb/pull/9) | Make setup.py python3 compatible | jerryli27 | open | `setup.py` prints | **Superseded** |
| [#11](https://github.com/chrisdonahue/nesmdb/pull/11) | Python 3 support | duhaime | open | whole package | **Mostly rejected**; one change reused |
| [#14](https://github.com/chrisdonahue/nesmdb/pull/14) | Use latest vgmplay source | XiaoxiMao | open | `setup.py` | **Diagnosis reused, fix rejected** |

---

## Issue #5 — the maintainer's own problem statement

Lists four obstacles: Python 2 `print` statements, relative imports, the
`cPickle` dependency, and — called out as the hard one — that "the initial
VGM processing in `vgm_ndr.py` relies heavily on Python 2's binary string
behaviour".

**Verdict: accurate and complete as far as it goes.** All four are fixed
(see `MIGRATION.md` §1–§4). The issue predates the dependency breakage that
now accounts for most of the remaining work: NumPy's NEP 50 promotion rules,
SciPy's `stats.mode` return shape, librosa's keyword-only signatures, the
removal of `distutils` and `scipy.misc`, and VGMPlay no longer compiling on
a current toolchain. None of those existed in 2018.

## PR #7 — `futurize --stage1`, dual 2/3 syntax

Changes `print` statements to `print()` under `from __future__ import
print_function`, converts implicit relative imports to explicit ones, and
shims `xrange = range` in four modules. The author described it as "a partial
fix", explicitly not a completed port; the maintainer replied that merging
would wait for full Python 3 support, and the author closed it 17 months
later.

* **Reused in spirit, not in code.** The `print()`, explicit-import and
  `xrange` conversions are all correct and all present here — but written
  without the `__future__` imports and `try: xrange / except NameError`
  shims, which only exist to keep Python 2 working and are dead weight now
  that 2.7 is out of scope.
* **Rejected:** nothing. The PR contains no incorrect change.
* **Insufficient on its own.** It is syntax-only and does not touch
  `bintypes.py`, so the package still would not have run: the VGM parser
  fails on byte/str semantics long before syntax matters.

## PR #9 — `setup.py` print statements

Three `print` statements parenthesized in `setup.py`. The maintainer asked
the key question on the PR — "Does this setup modification actually allow
you to install `nesmdb` in a way that works with Python 3?" — and received
no answer.

* **Superseded, not rejected.** The answer to the maintainer's question is
  no: making `setup.py` *parse* under Python 3 does not make the installed
  package work, and the `urllib.urlretrieve` call two lines below the
  changed code is itself Python 2 only. `setup.py` no longer exists here
  (replaced by `pyproject.toml`), so there is nothing to merge.

## PR #11 — the substantial attempt

Three commits, 19 files, +122/−79. This is the only proposal that attempts
the whole package, and the maintainer called it "a heroic and monumental
effort" and promised to test it. It was never tested or merged.

### Reused

* **`c2b = lambda x: struct.pack('B', x)[0:1]`** — correct, and the single
  most important fix in the PR. Python 2's `struct.pack('B', x)[0]` yielded
  one byte; Python 3 yields an `int`. This PR identified it and fixed it
  properly. The same fix is present here, written as a documented function.
* **`vgm = [c2b(0) for i in range(48*4)]`** — correct: the original's
  `flatten([EMPTYBYTE] * 48)` built 48 four-byte words, i.e. a 192-byte
  (`0xc0`) header, and the PR preserved that length rather than producing
  48 bytes. Reproduced here as `bytearray(48 * 4)`.
* **Removing `from scipy.misc import imsave as imwrite`** — correct; the
  import was unused and `scipy.misc` is gone.
* **`from __future__` removal aside, the mechanical `list(...)` wrapping of
  `dict.items()`, `zip()`, `range()` and `filter()`** — correct where the
  result is reused or mutated during iteration; adopted selectively, only
  where materializing is actually required (`notes[i] = list(zip(...))`,
  `tqdm(list(zip(fps, out_fps)))`). The remaining `list()` calls in the PR
  wrap read-only iterations and were dropped as noise.
* **The macOS `clock_gettime` rename and the `MACOSX = 1` makefile switch**
  — a real portability finding, carried into
  `scripts/build_vgm2wav.py`'s macOS path. NESMDB-002 later found it
  necessary but not sufficient: `MACOSX = 1` also forces libao back on. See
  `QUALIFICATION_MACOS.md` §4.

### Rejected

* **`b2lu`, `b2bu`, `b2lus`, `b2bus`, `b2c` changed to return
  `struct.unpack(...)[0:1]`.** This returns a **1-tuple**, not an integer.
  Every arithmetic and comparison use of these helpers therefore raises
  `TypeError` or `struct.error`. Verified on Python 3.12 against a synthetic
  VGM:

  | Call | Result with PR #11 |
  |---|---|
  | `vgm_to_ndr(vgm)` | `struct.error: required argument is not an integer` |
  | `vgm_simplify(vgm)` | `TypeError: sequence item 0: expected str instance, int found` |
  | `ndr_to_ndf(ndr)` | `TypeError: '>=' not supported between instances of 'tuple' and 'int'` |
  | `ndr_to_vgm(ndr)` | works |

  The first failure is on the very first statement of `vgm_to_ndr`
  (`b2p(vgm[0x04:0x08])` → `struct.pack('>I', (206,))`). The correct fix is
  to leave these returning `[0]`; the breakage was in `c2b` alone.

* **`b2h` left returning `bytes`.** `binascii.hexlify` returns `bytes` on
  Python 3, but every consumer compares the result against `str` literals
  (`version != '161'`, `byte == '61'`, `bhex[0] == '7'`,
  `arg1hex not in valid_registers`). Unchanged, those comparisons are all
  silently false, so `vgm_to_ndr` reports
  `NotImplementedError: Invalid version b'161'` and `vgm_simplify` falls
  through to `NotImplementedError: Unknown VGM command`. The PR does not
  address this. Here `b2h` decodes to `str`, which also keeps
  `nd_to_txt` emitting `apu,15,0f` instead of `apu,b'15',b'0f'`.

* **`vgm_simplify` left operating on `list(vgm)`,** which is a list of
  `int` on Python 3, while the body still calls `b2h(b)` on an element and
  `''.join(vgm[0x84:0x88])` on a slice. Both raise `TypeError`.

* **`int2b = lambda x: c2b(x) if isinstance(x, int) else x`** plus
  `flatten = lambda x: list(b''.join([int2b(i) for i in x]))`. This works,
  but it keeps the Python 2 design — a list whose elements are sometimes
  `int` and sometimes `bytes` of varying length, repeatedly flattened — and
  needs a type test on every element to stay coherent. Replaced with a
  `bytearray`, which is the Python 3 primitive for the job. Output bytes are
  identical.

* **`setup.py` raising replaced by `print('WARNING: ...')`** for "could not
  extract VGMPlay" and "error building VGMPlay". This converts a failed
  native build into a successful-looking install that crashes at first
  render, and the immediately following `os.path.isfile(bin_fp)` check then
  raises anyway from a less informative place. The underlying intent —
  letting users install without building VGMPlay — is right, and is met here
  by removing the native build from installation entirely.

* **`'six>=1.13.0'` added to `install_requires`.** `six` is never imported
  anywhere in the PR. Not carried over.

* **`python_requires='>=2.7'`.** Claims Python 2.7 and every Python 3
  simultaneously; the tree supports neither 2.7 (after these changes) nor
  3.12+ (before them). This project declares `>=3.12` and tests it.

### Why the breakage went unnoticed

The author stated on the PR that "my main use and test case was [the]
Colab notebook for converting MIDI files to NES WAV files". That path is
`midi → exprsco → rawsco → ndf → ndr → ndr_to_vgm → wav`. It never calls
`vgm_to_ndr`, `vgm_simplify`, `b2lu`, `b2bu` or `b2h`, and `ndr_to_ndf` is
reached only via `ndf_to_ndr` in the opposite direction — which is exactly
the one function in the table above that works. The PR is a correct port of
the subset its author exercised.

## PR #14 — VGMPlay no longer links

Replaces the pinned 0.40.8 tarball download with
`os.system("git clone https://github.com/vgmrips/vgmplay.git ...")` of the
default branch. The PR body gives a precise diagnosis:

> In the original 0.40.8 version source code of vgmplay, the
> VGMPlay_AddFmts.c and VGMPlay.c defines 'VGMEnd' twice […]
> `multiple definition of 'VGMEnd'` […] To fix the error, simply adding an
> 'extern' for 'VGMEnd' in the VGMPlay_ADDFmts.c can do it. It was done in a
> commit of 2020, which is not included in any released package of source
> code.

* **Diagnosis reused, and confirmed.** `bool VGMEnd;` is defined at
  `VGMPlay.c:398` and again at `VGMPlay_AddFmts.c:120`. GCC 10 (2020) made
  `-fno-common` the default, so the two tentative definitions now collide.
  Reproduced here with GCC 16:

  ```
  ld: obj/VGMPlay_AddFmts.o:(.bss+0x4): multiple definition of `VGMEnd';
      obj/VGMPlay.o:(.bss+0x2a): first defined here
  ```

* **Fix rejected.** Cloning an unpinned default branch during installation
  makes builds unreproducible, silently changes the audio renderer from
  under the published corpus, and executes network fetches at install time.
  `scripts/build_vgm2wav.py` instead keeps the 0.40.8 pin, verifies its
  SHA-256, and applies the author's own one-word fix (`extern bool VGMEnd;`)
  to the pinned source. Verified: unpatched + GCC 16 fails as above, patched
  links cleanly and renders correct audio.

* **One further blocker the PR did not reach,** because GCC 10-era compilers
  still defaulted to C17: VGMPlay 0.40.8 ships a private `stdbool.h`
  containing `typedef ... bool`, which C23 forbids. A compiler defaulting
  to C23 fails with `error: 'bool' cannot be defined via 'typedef'` before
  reaching the link step at all — observed here with GCC 16. The build
  script pins `-std=gnu11`.

---

## Net result

Nothing was merged wholesale. Of the five proposals, three changes were
reused as written (`c2b`, the 192-byte header, dropping `scipy.misc`), two
findings were reused with a different fix (the macOS `clock_gettime`
collision, the `VGMEnd` duplicate definition), and the remainder was either
superseded by removing `setup.py`, or incorrect. The two PRs that claimed a
working Python 3 port — #11 and #14 — were both verified against real input
before judgement, and #11's central claim did not hold.
