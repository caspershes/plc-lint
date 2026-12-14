# Source library fixtures

MathKit.fbslib and PumpKit.fbslib are synthetic source libraries authored for PLC Lint.
Both passed CODESYS 4 1.1.0.0 library check on 14 December 2026 with exit code 0.
The vendor compiler reported version 3.5.22.30 and pointer size 64.

Run against each folder on a machine with CODESYS 4 installed.

```bash
c4-cli library resolve --project MathKit.fbslib
c4-cli library check --project MathKit.fbslib
c4-cli library resolve --project PumpKit.fbslib
c4-cli library check --project PumpKit.fbslib
```

MathKit covers a public function in a subfolder. PumpKit covers a function block and a PUBLIC method.
These checks do not establish compatibility with every customer library.
The regression test modifies copies to exercise source line mapping and incomplete workspaces.
