# Reading Rattle compiler stderr

Keep the original process result alongside the diagnostics. For example, given
a trusted compiler command as a list of arguments in `command`:

```python
import subprocess

from pyrattl.compiler_diagnostics import parse_diagnostics

result = subprocess.run(command, capture_output=True, check=False)
diagnostics = parse_diagnostics(result.stderr)
assert b"".join(item.raw for item in diagnostics) == result.stderr
for item in diagnostics:
    if item.path is not None:
        print(repr(item.path), item.line, item.column, repr(item.message))
result.check_returncode()
```

The result keeps the command, exit status and both byte streams. Check the
exit status even when stderr is empty. Treat messages and paths as untrusted
text and avoid logging sensitive output.

The pinned [CLI renderer](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/cli/src/render.rt)
prints text. Each `error: ` or `note: ` header starts a record. The parser also
accepts compatible `warning: `, `help: ` and `error[CODE]: ` headers when a
tool emits them. The parser reads
an immediately following `--> path:line:column` for errors and the inline
locations for macro calls, borrows, moves and values in notes. Coordinates
are one-based. Missing or malformed positions stay `None`. The renderer
supplies no diagnostic code, so `code` stays `None`. A bracketed code is
retained when another supported frontend supplies one.

Empty stderr gives an empty tuple. Unrecognized initial output becomes a
record with no severity. Excerpts, counts and other trailing lines remain in
the preceding record's `raw` bytes. The `message` string uses UTF-8 replacement
for undecodable bytes. Parsing does not open files or validate that a reported
path exists.
