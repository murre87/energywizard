# NumPy security and legacy CPU upgrade review

Review date: 2026-11-11. Tracked in [#280](https://github.com/murre87/energywizard/issues/280),
following [#279](https://github.com/murre87/energywizard/pull/279) and the security
review in [#273](https://github.com/murre87/energywizard/issues/273).

The [November 17 follow-up](security-qualification-2026-11-17.md) adds a separate
OpenBLAS 0.3.34 candidate for the upstream QEMU CPUID dispatch fix. Earlier
candidate results below remain historical; production caps remain unchanged.

## Security coverage

Fresh PyPI metadata identifies 2.3.5, 2.4.6 and 2.5.4 as the latest published,
non-yanked patches in their respective series. OSV queries for those exact
versions return no advisories; pip-audit 2.10.1 also reports none for 2.3.5.
This establishes known-advisory scan results at the review date, not an absence
of bugs, exploitability or future vulnerabilities.

The reviewed [upstream security policy](https://github.com/numpy/numpy/security/policy)
and [security guidance](https://numpy.org/doc/stable/reference/security.html)
do not establish a guaranteed security-backport lifetime for 2.3.x. Do not infer
such a guarantee from a third-party lifecycle website or from a clean scan.

`numpy<2.4` permits 2.3.x patch updates and currently resolves to 2.3.5. Keep the
cap temporarily while qualifying the replacement, with another maintenance
review by 2026-12-11 (a project review date, not an upstream support deadline).
The existing daily image audits reject Python advisories regardless of the cap.
If a required security fix is unavailable below 2.4, keep releases blocked until
a compatible build or an explicitly reviewed change to supported CPUs is ready.
Do not suppress that advisory or weaken the compatibility test to make CI green.

## Tested upgrade approach

NumPy 2.4.6 supports Python >=3.11. NumPy 2.5.4 requires Python >=3.12, so adopting
2.5 also requires a separately tested Python/dependency upgrade.

Upstream documents [cpu-baseline=none](https://numpy.org/doc/2.4/reference/simd/build-options.html#targeting-older-cpus)
for older x86 CPUs. The evaluation Dockerfile builds 2.4.6 from its SHA256-pinned
PyPI source archive with that flag and explicitly selects Debian's reference
[BLAS/LAPACK](https://numpy.org/doc/2.4/building/blas_lapack.html). It does not use
native-CPU tuning or silently fall back to NumPy's internal BLAS replacement.
Reference BLAS may change performance; production workloads must be benchmarked.

Run from an amd64 Docker host:

```sh
python3 scripts/check_numpy_compat.py
```

The check builds three evaluation images and runs them without network access
under QEMU's `qemu64` CPU model. Python startup must succeed first. The upstream
2.4.6 wheel must then fail with a CPU-baseline error or a reported SIGILL; any
other failure is rejected. The capped 2.3.5 wheel and source-built 2.4.6 must pass
linear solves, inversion, FFT, pandas aggregation and scikit-learn regression.
This also exercises SciPy and the libraries installed from smartbox requirements.
The local amd64 run passed this three-way comparison: 2.3.5 and the source-built
2.4.6 passed, while the official 2.4.6 wheel reported SIGILL. Python itself
started successfully under the same CPU model.
All Docker builds run `pip check`. On WSL a piped crash handler can hang after
QEMU reports SIGILL; the harness bounds that negative control and removes its
uniquely named container. A timeout without CPU-fault evidence never passes.

The `numpy-compatibility-evaluation` workflow runs the same check for changes to
the evaluation tooling, or manually. These images are never published. The
`regression` Docker target additionally supplies pytest for application tests
against a disposable PostgreSQL instance.

## Native architecture and performance qualification

The same evaluation workflow also builds the capped 2.3.5 and source-built 2.4.6
stacks on native amd64 (`ubuntu-24.04`) and arm64 (`ubuntu-24.04-arm`) runners.
It runs the numerical smoke checks directly, without QEMU, and compares five
deterministic workloads: matrix multiplication, linear solve, FFT, pandas
aggregation and scikit-learn fitting. Both containers have the same two-CPU,
2 GiB limit and single-threaded BLAS settings. Five warmed timing samples,
medians, package versions, NumPy BLAS configuration and image IDs are retained
in 14-day artifacts. Ratios compare the two stacks on the same runner only;
cross-architecture or different-version comparisons are rejected.

Run the native check locally on either Docker host architecture:

```sh
python3 scripts/check_numpy_native.py --output numpy-native-report.json
```

The two `ew-numpy-native-*` image tags remain for inspection; remove those tags
after use. CI audits the actual candidate image with the existing Python/KEV/
Debian-fix policy, then removes both tags. This does not publish an image or
change production requirements. Timing ratios are evidence for review, with
no invented performance acceptance threshold. This is a numerical-stack probe,
not a replacement for full EW image/application startup, optional DHI validation,
representative production workloads or physical older-CPU testing.

Local amd64 qualification on 2026-11-11 passed numerical checks and `pip check`
for both stacks. In this small sample, the reference-BLAS candidate took about
7.6 times as long for matrix multiplication and 3.2 times as long for the linear
solve; FFT, pandas and scikit-learn timings were roughly comparable (0.93–1.07
times the capped stack). These are host-specific measurements, not universal
benchmarks. The substantial BLAS regression is additional evidence against
adopting this evaluation build unchanged. A faster BLAS choice would need its
own legacy-CPU compatibility and numerical validation before adoption.

## Adoption requirements

This evaluation does not change production requirements or Dockerfiles. Before
removing the cap:

1. Build and install the reviewed wheel in each affected image, including the
   optional DHI images, and supply its BLAS/LAPACK runtime libraries. Verify
   dependency resolution cannot replace it with an incompatible upstream wheel.
2. Update the requirements and every image together. Replace the literal-cap
   regression assertion with verified artifact/CPU compatibility coverage.
3. Run full application regression, image security and startup checks for amd64
   and arm64, plus performance checks and validation on actual older hardware.
   Emulation and a native amd64 test run do not establish all of these.
4. Review wheel provenance, build dependencies and maintenance ownership. The
   pinned source/base do not make apt and isolated build dependencies hermetic.

PR #279 only loosens a requirements cap; it does not implement this build or
validation path. It must not be treated as an automatically safe upgrade, nor
should its failure become justification for freezing NumPy indefinitely.

## OpenBLAS comparison candidate

The evaluation Dockerfile also provides candidate-openblas, built from the same SHA256-pinned NumPy 2.4.6 source with cpu-baseline=none and explicit OpenBLAS BLAS/LAPACK selection (https://numpy.org/doc/stable/building/blas_lapack.html). It uses Debian pthread OpenBLAS and one thread, with a separate source builder. This does not establish the BLAS library's physical legacy-CPU compatibility.

Run python scripts/check_numpy_native.py --candidate-target candidate-openblas --output numpy-openblas-report.json for paired native measurements, and python scripts/check_numpy_compat.py --candidate-target candidate-openblas for the controlled qemu64 numerical probe. Defaults still evaluate the reference-BLAS candidate. CI evaluates both candidates on native amd64/arm64, audits each exact candidate image, and probes both under qemu64. Reports identify the selected target and exact image IDs. Production requirements and all adoption requirements above remain unchanged.

Local amd64 evaluation on 2026-11-13: OpenBLAS/capped ratios were 1.05 matrix multiply, 1.07 solve, 1.07 FFT, 0.97 pandas and 1.02 sklearn. The controlled qemu64 probe passed Python startup and the capped stack, reproduced upstream wheel rejection, and rejected this OpenBLAS candidate with SIGILL. The exact failing instruction/library was not isolated. This candidate is therefore rejected for adoption; native performance alone is insufficient. Machine-readable image identities and measurements are in numpy-openblas-evaluation-2026-11-13.json.

CI records a known CPU rejection only when explicitly requested for the OpenBLAS experiment, after the existing controls succeed. The artifact status is rejected_cpu, never a compatibility pass. Numerical errors, infrastructure failures, unclassified timeouts, and default strict-mode rejections still fail the job. This permits collecting negative experimental evidence without weakening the reference candidate's compatibility gate.

### Follow-up: isolate the qemu64 dispatch failure

The earlier rejection is retained, but its cause is now narrower than a general
NumPy baseline failure. Isolated Python/import/solve/pandas/scikit-learn probes
passed. NumPy inverse failed; the QEMU instruction trace ended at `femms` while
OpenBLAS reported its automatically selected Opteron kernel. Forcing Prescott
passed the isolated inverse. This is diagnostic evidence, not a runtime override.

QEMU's [qemu64 definition](https://github.com/qemu/qemu/blob/v10.0.0/target/i386/cpu.c#L2381)
reports AMD family 15 without 3DNow feature bits. OpenBLAS 0.3.29's
[family-based dispatch](https://github.com/OpenMathLib/OpenBLAS/blob/v0.3.29/driver/others/dynamic.c#L806)
selects an Opteron path. Together with the trace and controlled changes below,
this identifies a dispatch/model interaction; it does not prove failures on all
physical older CPUs or that other failure paths are absent.

The script now accepts three fixed `--cpu-model` choices:

| Choice | QEMU CPU string | Local OpenBLAS result |
|---|---|---|
| `qemu64` (unchanged default) | `qemu64` | Original CPU rejection retained |
| `intel-v1` | `qemu64,vendor=GenuineIntel` | Full numerical smoke passes; Prescott selected |
| `amd-3dnow` | `qemu64,+3dnow,+3dnowext` | Full numerical smoke passes; Opteron selected |

For both additional models Python startup and capped numerical controls passed,
and the upstream NumPy 2.4.6 wheel still failed the required CPU control. Neither
run sets `OPENBLAS_CORETYPE`. These are emulated profiles, not a comprehensive
CPU matrix. The default rejection is not removed or reclassified as a pass.
CI runs the two additional profiles strictly: no rejection exemption is allowed.
Use `--output PATH` to retain a successful strict result, including the exact
image, CPU string and control outcomes. Smoke logs identify the current numerical
stage and successful results report BLAS kernel/version metadata.

The existing JSON evidence retains the original native timings/rejection and now
includes the isolated probes, trace tail and additional controlled results. Each
trial identifies its own image; diagnostic-only smoke changes can produce a new
image ID. Production requirements and the physical/application/security adoption
gates remain unchanged. The OpenBLAS candidate is still not approved for adoption.

## Re-check 2026-12-08 (before the 2026-12-11 review date)

Production caps are unchanged in all six places (`smartbox/requirements.txt`,
`ewapp`/`webdashboard` `Dockerfile` + `Dockerfile.dhi`, `ha-addon/smartbox/Dockerfile`):
`numpy<2.4`, because upstream 2.4 wheels require x86-64-v2 (#202).

Fresh evidence on 2026-12-08:

- `pip install --dry-run 'numpy<2.4'` still resolves to 2.3.5; unconstrained
  `numpy` resolves to 2.5.5.
- `pip-audit 2.10.1 -r <file with numpy==2.3.5> --disable-pip --no-deps` and the
  same for `numpy==2.4.6` both report "No known vulnerabilities found". This is a
  dated known-advisory result, not a support guarantee (see Security coverage).
- No advisory therefore forces an immediate cap change, and none has been
  suppressed. The daily image audit remains the release gate.

Adoption of the source-built 2.4.6 candidate is still blocked on the items in
"Adoption requirements" above, in particular validation on physical older x86
hardware and full application-image qualification; the OpenBLAS 0.3.34 candidate
passing emulated legacy profiles does not replace those. Next maintenance
review by 2027-01-08 (project review date, not an upstream support deadline),
or immediately if an advisory appears below the cap.

## Re-check 2026-12-22 (#280)

Production caps are still unchanged in all six places (`numpy<2.4`, resolving to
2.3.5). Nothing in this re-check makes the source-built candidate safe to adopt:
physical older-x86 validation and full application-image qualification are still
missing, so the cap stays and no upgrade is built into production images yet.

Known-advisory status as of 2026-12-22: the published OSV advisories for NumPy
are the eight historical ones (fixed in 1.22 or earlier); none matches 2.3.5,
2.4.6 or the current 2.5.5. That is a dated known-advisory result, not a support
guarantee for 2.3.x (see Security coverage), and it does not remove the need for
the upgrade path. The daily image audit remains the release gate: if an advisory
appears that is only fixed at or above 2.4, releases stay blocked until a
compatible build or an explicitly reviewed change of supported CPUs is ready.
The advisory is never suppressed to preserve the cap.

Next maintenance review by 2027-01-08 (project review date, not an upstream
support deadline), or immediately if an advisory appears below the cap. At that
review the open question is unchanged: qualify the cpu-baseline=none candidate on
physical legacy hardware, or make an explicit, reviewed decision to drop the
oldest x86 CPUs — not a silent freeze.
