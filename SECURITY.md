# Security policy

Security fixes target the latest release. Check the [releases](https://github.com/sergey15g/InfraDiff/releases)
before reporting a problem.

## Reporting a vulnerability

Use **Security → Report a vulnerability** on GitHub if available. If this
option is missing, open an issue asking the maintainer to arrange private
contact. Leave the vulnerability details out of the public issue.

In a private report, include the InfraDiff and Python versions, operating
system, expected behavior, observed behavior and a minimal example made
entirely of synthetic records. Keep real tables, credentials, personal data,
private filenames and unredacted logs out of all reports and attachments.

## Protecting data during comparison

InfraDiff runs locally. The comparison code does not contact a service or
send telemetry. Installation and CI can fetch dependencies.

- For shared logs, use `--quiet` to return only an exit status. Counts reveal
  volumes and positions reveal locations. The keys report discloses identifiers
  and changed field names. It is the usual default, including in the Python API.
- Keep secrets out of command arguments. Process listings, command history,
  shell tracing and CI logs can expose them even in quiet mode.
- The index and sorted merge do not write intermediate tables. Only external
  sorting creates temporary files. Use a trusted disk-backed directory and
  restrict access to the account running InfraDiff. Temporary blocks are
  authenticated and encrypted with per-file keys held in process memory.
- A privileged local observer, swap, crash dumps and the size and timing of
  I/O are outside this protection. Input files and saved reports are not
  encrypted by InfraDiff.
- Use OS resource limits for untrusted or very large inputs. A large record,
  many columns or a detailed report can exhaust memory. The sort-buffer target
  is separate from total memory and disk limits. Avoid comparing files that
  other processes are actively rewriting.
