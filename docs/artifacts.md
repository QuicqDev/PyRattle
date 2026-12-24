# Compiler output ownership

[External project](external-project.md) describes the source review for
[PyRattle #18](https://github.com/QuicqDev/PyRattle/issues/18). The paths
below refer to anthropics/rattle at `3237c1496bb7566637d2bacf51c67d8c984d4e56`.
The checkout supports [Bazel builds](build.md) and [standalone compilation](compiler.md).
The private helper in
[`_artifacts.py`](../src/pyrattl/_artifacts.py) covers one wrapper-managed
executable on Unix. It does not invoke Bazel.

## Bazel owns the external project's outputs

`bazel build --nobuild :program` requests analysis only. Never collect an
old executable after analysis or a failed build. After a successful full
build, the handoff is `program` under the matching `bazel info bazel-bin`
directory. Leave it there. Never run staging cleanup through workspace
convenience symlinks.

The [binary rules][rules] and [proof rules][proofs] declare the following
paths in Bazel's output tree. These are action names and possible outputs.
Bazel may skip unused actions or satisfy them from cache.

| Owner or step | Paths for the root target |
| --- | --- |
| Compile | `program.rti`, `program.rtc`, `program.rtb`, `program.rtg`, `program.rtm`, `program.rto`, `program.rts`, `program.program.rts`, `program.crates.rts`, `program.test-list` |
| Proof | `program.contracts`, `program.contracts.{below,layouts,records}`, `program.theorem`, conditional `program.linked-theorem` or `program.typing`, `program.verdict`, and each prover step's appended `.cache/` directory |
| Publish | `program` from the verdict by default, or from `program.unproved` in unproved mode. The conditional `program.verdict.axioms` is absent for this fixture. |

Dependency outputs, logic directories, validation actions, runfiles, test
logs and caches stay with Bazel too. The fixture declares no test target.
None of these filenames establishes proof status.

## Wrapper-owned executable

The [driver][main] calls [remove_old_output][disk] before compiling.
The [argument checks][args] compare names and cannot protect all filesystem
aliases or derived paths. See [upstream #150][issue].

Pass the helper all existing inputs and a new destination in an existing,
trusted directory. The callback receives an absolute path `P` inside a
fresh private directory next to the destination. Use only `P` for
`--output`. Never pass the final destination to the driver.

| Path | Treatment |
| --- | --- |
| `P` | Only candidate for publication |
| `P.axioms` | Driver may remove or write this list. Private to the invocation |
| `P.N.partial` | Driver tries successive numbers starting at zero and renames the completed file to `P` |
| `P.partial` | [Executable patching][patch] can rename, modify and remove this file |
| `--codegen-output *.rtc`, `--export-output *.rtg` | Separate interface and bodies steps. Bazel supplies these in the example. Outside the single-executable helper's scope |

A tool that needs more output flags, a persistent axiom list or a proof
cache needs its own explicit staging contract. Never infer ownership of a
neighbor from a suffix.

The helper requires live inputs and rejects every occupied destination,
including relative aliases, hard links and dangling symlinks. After zero
exit it requires a nonempty, singly linked regular file with the owner
execute bit. A hard link publishes it without overwriting a late arrival.
Filesystems without hard links fail closed. The compiler remains responsible
for content validity.

The callback must wait for all writers to stop even on interruption.
Cleanup removes only the private tree, checking its identity first. The
parent must remain stable and the compiler must be trusted. This is no
sandbox against concurrent directory substitution. A crash can leave a
private directory behind. Once the link succeeds, interruption or cleanup
failure can leave the complete executable published. Never roll it back by
unlinking a user-visible name.

[rules]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/rules.bzl
[proofs]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bazel/proofs.bzl
[main]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/rattle/src/main.rt
[disk]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/src/disk.rt
[args]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/src/arguments.rt
[patch]: https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/rattle/src/build/executable.rt
[issue]: https://github.com/anthropics/rattle/issues/150

## Pull Python distributions from GitHub Packages

The [pyrattl package](https://github.com/QuicqDev/PyRattle/pkgs/container/pyrattl)
stores a wheel and a source archive as an OCI artifact. Use
[ORAS](https://oras.land/docs/installation) to download both files.
For a private package, first run `oras login ghcr.io` with your GitHub
username and a classic personal access token with `read:packages` and
access to the package. Choose a published tag from the package page.

```sh
version=0.1.3
oras pull "ghcr.io/quicqdev/pyrattl:$version" -o dist
sha256sum "dist/pyrattl-$version-py3-none-any.whl" "dist/pyrattl-$version.tar.gz"
```

Compare both digests with the file details on
[PyPI](https://pypi.org/project/pyrattl/#files) for that version.
Neither file includes a Rattle compiler.

### Maintaining the mirror

The original 0.0.1 upload was manual. Keep that manifest available.
[Mirror pyrattl to GHCR](../.github/workflows/packages.yml) reads its media
types by digest and copies the verified PyPI files without rebuilding them.
After **Publish pyrattl** succeeds on main, the mirror looks for the same
commit and publication run link in the GitHub release. Keep that link in
the release notes. A rehearsal produces no matching release.

If the workflow lacks write access, open the package page, then **Package
settings → Manage Actions access → Add repository**. Select
**QuicqDev/PyRattle** and set its role to **Write**. Leave visibility unchanged.

To backfill or retry, open **Actions → Mirror pyrattl to GHCR → Run workflow**,
choose **main**, and enter one PyPI version without a leading `v`. Wait for
each run to finish before starting another. Matching version tags are reused.
A digest conflict stops the run. Only the highest stable version across GHCR
and non-yanked PyPI releases can set `latest`.
