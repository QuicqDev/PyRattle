"""Check Rattle sources and fixtures without requiring a Rattle compiler."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BRIDGE = Path(__file__).resolve().parents[1] / "rattle/library/json_bridge"
READER = BRIDGE / "src/reader.rt"
DIALECT = "#![dialect(Rust)]"
ERRORS = {
    "clean_eof": "CleanEof",
    "truncated": "Truncated",
    "invalid_frame": "InvalidFrame",
    "too_large": "TooLarge",
}


def reader_cases():
    for case in json.loads((BRIDGE / "tests/reader_cases.json").read_text("utf-8")):
        chunks = [
            bytes.fromhex(chunk)
            if isinstance(chunk, str)
            else bytes.fromhex(chunk["hex"]) * chunk["repeat"]
            for chunk in case["chunks"]
        ]
        yield case["name"], case["limit"], chunks, case.get("error")


class BoundedReaderTests(unittest.TestCase):
    def test_source(self):
        source = READER.read_text("utf-8")
        self.assertTrue(source.startswith(DIALECT))
        self.assertIn(
            "pub fn read_frame(limit: u32) -> Result<Bytes, ReadError>", source
        )
        self.assertIn("input.read(buffer)", source)
        self.assertIn("frame[used..]", source)
        self.assertIn("used == limit", source)
        self.assertNotIn("read_to_end", source)
        for variant in ERRORS.values():
            self.assertIn(f"ReadError::{variant}", source)

    def test_fixtures(self):
        sizes = set()
        for name, limit, chunks, error in reader_cases():
            with self.subTest(name=name):
                self.assertTrue(all(chunks))
                data = b"".join(chunks)
                sizes.add((limit, len(data)))
                if len(data) > limit:
                    expected = "too_large"
                elif not data:
                    expected = "clean_eof"
                elif not data.endswith(b"\n"):
                    expected = "truncated"
                elif b"\n" in data[:-1] or b"\r" in data[:-2]:
                    expected = "invalid_frame"
                else:
                    expected = None
                self.assertEqual(error, expected)
        self.assertIn((4096, 4096), sizes)
        self.assertIn((4096, 4097), sizes)

    @unittest.skipUnless(shutil.which("rustc"), "optional Rust dialect cross-check")
    def test_read_loop(self):
        # Compile the unchanged reader body as Rust. Each chained slice forces
        # a short read. Verify the exact unread tail after an overflow probe.
        source = READER.read_text("utf-8").removeprefix(DIALECT)
        checks = [
            r"""
            struct FailOnce(Option<io::ErrorKind>);
            impl Read for FailOnce {
                fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
                    match self.0.take() {
                        Some(kind) => Err(kind.into()),
                        None => Ok(0),
                    }
                }
            }
            let interrupt = FailOnce(Some(io::ErrorKind::Interrupted));
            let mut retry = interrupt.chain(&b"1\n"[..]);
            assert_eq!(read_from(&mut retry, 2), Ok(b"1\n".to_vec()));

            let failure = io::ErrorKind::BrokenPipe;
            let mut probe = (&b"1\n"[..]).chain(FailOnce(Some(failure)));
            assert_eq!(read_from(&mut probe, 2), Err(ReadError::Io(failure)));
        """
        ]
        for index, (_, limit, chunks, error) in enumerate(reader_cases()):
            stream = "io::empty()" + "".join(
                f".chain(&{list(chunk)}[..])" for chunk in chunks
            )
            data = b"".join(chunks)
            result = (
                f"Err(ReadError::{ERRORS[error]})" if error else f"Ok(vec!{list(data)})"
            )
            tail = list(data[limit + 1 :])
            checks.append(f"""
                let mut input = {stream};
                assert_eq!(read_from(&mut input, {limit}), {result}, "case {index}");
                assert_eq!(input.bytes().collect::<io::Result<Vec<_>>>().unwrap(), vec!{tail});
            """)
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "reader"
            subprocess.run(
                ["rustc", "--edition=2021", "-", "-o", binary],
                input=source + "fn main() {\n" + "".join(checks) + "}\n",
                text=True,
                check=True,
                timeout=60,
            )
            subprocess.run([binary], check=True, timeout=10)


if __name__ == "__main__":
    if sys.argv[1:3] == ["--case", "bounded_reader"]:
        sys.argv[1:3] = ["BoundedReaderTests"]
    unittest.main()
