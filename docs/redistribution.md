# Should PyRattle distribute native binaries?

**Proposal for [#30](https://github.com/QuicqDev/PyRattle/issues/30), pending maintainer confirmation.**
Defer both options. The conditions below are recommendations for review.
Keep `pyrattl` a pure Python bridge. Users supply a trusted executable or
[build the toolchain separately](installation.md). Installation, import and
execution should never fetch or update native code.

| Candidate | Benefit | Recommendation and scope for reconsideration |
| --- | --- | --- |
| Prebuilt Rattle toolchain | Saves a four-to-six-hour bootstrap on 12 cores with 32 GiB RAM. | Defer. A compiler alone leaves users needing matching libraries, build rules and external tools. Consider a separately versioned, opt-in archive with a tested dependency manifest and explicit paths. Leave Bazel, Bazelisk and Rust user-managed. |
| One compiled program in a platform wheel | Users of that program can skip the compiler and build environment entirely. | Defer pending review of a specific target. Prefer this smaller scope for a first pilot. The application owner should package its executable and runtime files in a separate project, depend on the bridge and test the installed path and execute permissions. |

This assessment uses [upstream source][tree] at
`3237c1496bb7566637d2bacf51c67d8c984d4e56`. No native artifact was built,
audited or approved for release.

## What would we have to license?

The bridge's [MIT license](../LICENSE) covers its own code. For upstream
material covered by [Apache-2.0 §4][license], include the license, mark
modified files prominently, retain applicable attribution and other required
notices in distributed source, and reproduce relevant NOTICE attributions
in a readable form. Start with the [root NOTICE][notice] and follow its
references. Include the applicable texts and copyright notices inside the
archive or wheel, available offline.

- **Toolchain.** The [final compiler][build] statically links AnTT and
  includes musl. Include [musl's MIT notice and component terms][musl].
  Review [AnTT's notices][antt], Rust runtime and actual Cargo dependencies
  using the [bootstrap image and patched build inputs][steps]. For bundled
  sources or embedded data, trace mathlib, library and x86-model content
  too. The [Linux model notice][linux] distinguishes syscall constants from
  Linux files. A reference in a notice alone cannot establish what shipped.
- **Program.** Confirm rights to the application and assets. Inspect the
  [binary rule][rules], link inputs and final image for included standard
  library code, generated tables, runtime and foreign libraries. For example,
  [Rattle's NOTICE][rnotice] identifies MIT or Unlicense memchr ports and
  Unicode License v3 data in core. Record the selected license for each
  dual-licensed component and include required notices where used. C or Rust
  dependencies can introduce libc and separate obligations. Compiler use
  alone does not establish that the output contains AnTT or inherits the
  compiler's license.

Require a reviewed inventory mapping each shipped component to its version,
origin, license, modifications and obligations. Resolve any source or
relinking requirements and unclear rights before release.

## Platform and execution

[Upstream][build] specifies x86-64 Linux with AVX2 for the toolchain.
Its 16 GiB memory and roughly 10 GB disk guidance describes development.
Measure each program's own requirements. Conservatively require the same
CPU and OS until generated instructions and every native dependency have
been checked. Test with and without usable AVX2, including OS support for
saving vector state. Reject unsupported or unknown hosts before launching
the executable. [Tool discovery](toolchain.md) does not check AVX2.

A [wheel platform tag][tags] such as `linux_x86_64` cannot express AVX2.
Never put these files in `py3-none-any`. Inspect ELF headers, interpreter,
needed libraries and symbol versions without executing the file. Establish
the minimum kernel and libc, test clean supported systems and check the
actual wheel against the applicable manylinux or musllinux policy before
claiming either tag. The compiler's musl build target cannot determine an
application's ABI. Offer no macOS, Windows or ARM binaries at this pin.

## Size and hosting budget

- At PyRattle `d1f147375f307a00e01d564eb4c4ea13059c56a5`, a clean
  `uv build --wheel` with Hatchling 1.33.0 produced a **32,607-byte**
  bridge wheel (86,400 bytes summed over 22 uncompressed ZIP entries).
- At the upstream pin, the [compiler][compiler-tree] and [library][library-tree]
  source trees total 144,550,922 and 27,975,296 bytes respectively. These
  are sums of blob sizes by path from each complete recursive Git tree,
  including tests and symlink text. Neither these counts nor bootstrap disk
  usage predicts compressed binary size.
- Measure the complete download and unpacked footprint for each candidate,
  including licenses and runtime files. [PyPI's documented defaults][limits]
  are 100 MB per file and 10 GB per project, or 200 MB and 20 GB for
  organization-owned projects. Confirm actual quotas and retained versions
  before choosing a host.

For planning, a hypothetical 80 MB archive downloaded 1,000 times per
month costs 80 GB of transfer and 0.96 GB of storage for 12 retained
versions. A 5 MB application wheel at the same volume uses 5 GB and
0.06 GB respectively (decimal units, one platform). Multiply storage by
the number of variants and sum downloads across them. Apply host rates
and allowances, add build, signing and rebuild costs, and require an owner
and budget before committing to hosting. These examples are neither size
estimates nor price quotes.

## Release and update conditions

1. Pin source commits, locks, tools, target, flags and build environment.
   Use isolated builders and private caches. For a toolchain, record the
   [full bootstrap][bootstrap], stage 4/5 comparison and final SHA-256.
   A supplied seed adds trust. Matching stages do not verify the compiler.
   For an application, record the compiler digest, target and test results,
   preserving [proof scope](proof.md) and [assumptions](assumptions.md).
2. Require independent rebuild comparison and investigate differences.
   Sign provenance binding inputs and builder identity to final archive or
   wheel and executable SHA-256 digests. Verify against a separately trusted
   signer and pinned digests before installation and check the extracted
   executable before use. Reject mismatches. A checksum from the same
   untrusted download cannot authenticate a publisher.
3. Assign maintainers to monitor upstream and dependency advisories.
   Version toolchains independently and track affected applications by
   compiler and library digest. Rebuild affected outputs, repeat notice,
   compatibility and integrity checks, and publish fixes under new immutable
   versions. On compromise, withdraw or yank affected versions, announce
   revoked hashes and safe replacements, and require explicit upgrades.
   Yanking cannot protect existing installs or exact pins.

[tree]: https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56
[license]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/LICENSE
[notice]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/NOTICE
[build]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md
[musl]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bootstrap/LICENSE-MUSL
[antt]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/antt/NOTICE.md
[steps]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bootstrap/steps.sh
[linux]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/x86-model/x86-user/NOTICE
[rules]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl#L464-L500
[rnotice]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/NOTICE
[tags]: https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/
[compiler-tree]: https://api.github.com/repos/anthropics/rattle/git/trees/c91a0b500844e93ea798f7e8db080ac7cb310a9d?recursive=1
[library-tree]: https://api.github.com/repos/anthropics/rattle/git/trees/9af1aba2082c1cb9804ea16da728d446014094fa?recursive=1
[limits]: https://docs.pypi.org/project-management/storage-limits/
[bootstrap]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bootstrap.sh
