# Reporting a vulnerability

Use GitHub's [private vulnerability report form](https://github.com/QuicqDev/PyRattle/security/advisories/new)
for suspected vulnerabilities in pyrattl or its distribution process. Sign in
to GitHub and keep the details out of public issues and pull requests.

Include the affected version or commit, installation source, Python version,
OS and architecture, the impact and any prerequisites. Provide minimal steps
with synthetic data and sanitized output. Omit secrets, personal data and
untrusted binaries. Use the private report for follow-up and coordinate
disclosure there.

## Execution boundary

Only run executables you trust. The child inherits the caller's environment
and runs with the caller's permissions. Control the executable path and working
directory, validate arguments for the target program and limit access to
sensitive files and environment variables. Passing arguments without a shell
still allows a program to interpret options.

Set a timeout and bound input and output sizes. A timeout does not limit memory
or guarantee termination of descendant processes. Treat captured output and
exceptions as potentially sensitive. Validate response data before use.
pyrattl does not verify executable provenance, Rattle proofs or application
data schemas.
