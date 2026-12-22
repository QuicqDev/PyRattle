# JSON over standard I/O

Each `run_json(executable, payload, *args, timeout=None)` call starts one
process for one exchange. The executable receives `args` as command-line
arguments. Both directions use UTF-8 text.

## What the executable reads

Read one line from stdin. Python serializes the payload with
`json.dumps(payload, ensure_ascii=False, allow_nan=False)`, appends a newline
and closes stdin after writing. Non-ASCII characters such as 雪 travel as
UTF-8. A newline inside a string travels as the two characters `\n`, so it
doesn't end the request. For example, this request occupies one line.

```json
{"message": "雪\nhello"}
```

Serialization happens before launch. Unsupported objects raise `TypeError`.
Non-finite floats (`NaN`, positive infinity and negative infinity) raise
`ValueError`, even inside a list or object.

## What the executable writes

Write one JSON value to stdout and send diagnostics to stderr. After a
successful exit, Python passes all of stdout to `json.loads` and returns the
decoded value. A scalar such as `false` is sufficient. Surrounding JSON
whitespace and pretty printing are fine. The final newline is optional.

Empty or whitespace-only stdout, a truncated value, a UTF-8 byte order mark,
extra documents and log lines mixed with JSON raise `json.JSONDecodeError`.
The exception's `doc` contains the decoded stdout. Successful calls discard
stderr, so use `run` if you need both streams.

## Failures and precedence

- Launch failures propagate as `OSError` subclasses such as `FileNotFoundError`.
  Exceeding the timeout raises `subprocess.TimeoutExpired`.
- Invalid UTF-8 on either captured stream can raise `UnicodeDecodeError`
  before the exit status or JSON is checked.
- With decodable streams, a nonzero exit raises `subprocess.CalledProcessError`
  with `returncode`, `stdout` and `stderr`. This takes precedence over JSON
  parsing, even when stdout contains a valid result.
- A zero exit allows JSON parsing. Malformed syntax is a protocol error
  (`json.JSONDecodeError`), even when stderr contains an explanation.

## Compatibility with Python's decoder

The response decoder accepts the nonstandard tokens `NaN`, `Infinity` and
`-Infinity` as floats. Even a JSON number such as `1e400` can overflow to
infinity. Quoted tokens remain strings. A decoded non-finite float therefore
cannot be sent back unchanged through `run_json`.

For interoperability, emit finite numbers and validate decoded numbers with
`math.isfinite` where required. Rejecting non-finite responses would break
callers that currently consume them. Review that change separately and
account for both explicit tokens and overflow before enforcing stricter
decoding.
