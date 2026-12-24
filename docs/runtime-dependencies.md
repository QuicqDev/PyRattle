# ELF runtime dependency inspection

`pyrattl.runtime_dependencies.inspect_runtime_dependencies` audits a Linux
x86-64 ELF image by reading its `PT_INTERP` and dynamic string metadata. It
returns the ELF interpreter and `DT_NEEDED` entries, along with optional
`DT_SONAME`, `DT_RPATH` and `DT_RUNPATH` values.

The inspection is bounded and read-only. It caps the image, program header,
dynamic table and string table sizes. It does not invoke `ldd`, consult the
system loader, import libraries or execute the image. A malformed or
unsupported image raises `ElfInspectionError`.

```python
from pyrattl.runtime_dependencies import inspect_runtime_dependencies

report = inspect_runtime_dependencies("dist/my-program")
print(report.interpreter)
print(report.needed)
```

The result describes metadata embedded in the file. It does not prove that a
named library exists on the current host or that its ABI and symbol versions
are compatible.
