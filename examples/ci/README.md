# Compile and lint CODESYS 4 in GitHub Actions

[The workflow](codesys4.yml) runs the CODESYS compiler and PLC Lint as separate steps. Compile
checks the selected application or source library. Lint runs even if Compile fails, shows a
job summary, and annotates the source where a finding has a file and line. High-severity
findings fail the job by default. Both tools run on the runner.

1. Copy `codesys4.yml` to `.github/workflows/codesys4.yml` in your PLC project repository.
2. Set `C4_PROJECT` to the repository-relative path of your `.fbsdev` or `.fbslib` directory.
   Use a path without spaces because the PLC Lint Action splits its path input on spaces.
   For a device project, set `C4_APPLICATION` to the `.iecapp` path within that directory.
3. Use a Linux self-hosted runner with the `codesys4` label. Under the runner account, put
   `c4-cli` on `PATH` and configure its runtime, required compiler and device descriptions,
   and access to the project’s library repositories. The project needs its
   `Libraries.lock.json`. If your target needs a device description cache or other
   project-specific setup in a fresh checkout, add that setup before Compile.
4. Put the workflow on the default branch and select **Actions → CODESYS 4 compile and lint
   → Run workflow** on a trusted ref. For automatic runs, use a protected branch in a
   trusted repository or provision isolated ephemeral runners for untrusted code.
   [GitHub runner security](https://docs.github.com/en/actions/reference/security/secure-use).

The compiler restores pinned dependencies into the checkout before the check.
A device project uses [`bootapp compile --dry-run`](https://content.helpme-codesys.com/en/CODESYS%204/_c4_commandline_c4_cli_bootapp.html).
A source library uses [`library check`](https://content.helpme-codesys.com/en/CODESYS%204/_c4_commandline_c4_cli_library.html)
with a pointer size of 32 bits. Set `--pointer-size 64` for a 64-bit target
or run both checks if you ship for both. The workflow does not download the application to a PLC.

For a mixed workspace, point the Lint step's `path` at the `.fbsws` file and keep
`C4_PROJECT` pointed at the member to compile. Add a Compile step per additional
application or library that needs compiler validation.
