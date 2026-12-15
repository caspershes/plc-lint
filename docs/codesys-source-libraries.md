# CODESYS 4 source libraries

PLC Lint Community analyzes `.fbslib` source folders locally. The initial support
shipped in v1.12. The current source also checks literal division by zero inside
nested methods, actions and property accessors, with the original file and line.
This additional check is not present in the v1.12 executable.

## Run a library or workspace

From the public repository checkout:

```sh
python cli.py examples/c4/MathKit.fbslib --json --fail-on high
python cli.py examples/c4/PumpKit.fbslib --json --fail-on high
python cli.py examples/c4/mixed.fbsws --json --fail-on high
python tests/c4_library.py
```

The mixed workspace contains `st_clean.fbsdev`, `MathKit.fbslib` and
`PumpKit.fbslib`. Its JSON report has three entries. A missing workspace member
causes a failure instead of silently reporting success for the remaining members.
MCP `lint_file` accepts the same folder and workspace paths; multiple members are
returned in `projects[]`. GitHub Actions uses the same CLI and can receive the
workspace path as its `path` input.

## Coverage and limits

- ST functions and function blocks are read at the library root and in subfolders.
- Public library POUs are not treated as unused merely because their callers are
  in another project.
- Nested methods, actions and ST property accessors are read for identifier usage
  and declaration checks. The current source checks literal division by zero in
  their bodies. Other structural rules are not yet systematically applied to
  these nested bodies. A clean result does not mean full method coverage.
- Dependencies are reported but not traversed or analyzed automatically. Include
  source dependencies explicitly as workspace members when you want them checked.
- Unknown source objects are listed in coverage notes. Inspect these notes even
  when the exit code is zero.
- `.fbslib.zip`, `.fbslibpack` and `.compiled-library-v3` are not direct inputs.
  Use the source folder. Compiled libraries do not provide source code for review.
- The compatibility examples are two small libraries written for this project.
  Third-party library coverage and every CODESYS version have not been validated.
- Static analysis does not replace compiler checks, functional tests or commissioning.

CODESYS documents the source and compiled formats in its
[library format reference](https://content.helpme-codesys.com/en/CODESYS%204/_c4_library_formats.html).

## Reproduce the regression

`tests/c4_library.py` checks the clean examples and mixed workspace, then inserts
a division by zero into a temporary copy of a function and a public FB method.
It checks the finding and source location through the engine, CLI and MCP,
checks a missing workspace member, and verifies that an unknown library object
is reported. Original examples are not modified.

The Action workflow also checks the three-member workspace on every push.
Compiler validation is separate: run `c4-cli library check --project <copy-of-library>
--pointer-size 32,64` in a working CODESYS 4 installation. CODESYS is not required
to run PLC Lint.
