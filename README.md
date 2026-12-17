# PLC Lint: static analysis for CODESYS / PLCopenXML

**Drop a PLC project export on it, get a quality report in ~10 seconds.**

Your project compiles clean and still ships with an uncalled timer, a truncated
setpoint, or a divide-by-a-variable-that's-sometimes-zero. The compiler doesn't
catch it, because the syntax is valid. PLC Lint does.

👉 **Try it free (no signup): [plc-linter.com](https://plc-linter.com)** &nbsp;·&nbsp; **Run it locally: [plc-lint.exe](https://github.com/caspershes/plc-lint/releases/latest)** &nbsp;·&nbsp; **[Live sample report](https://plc-linter.com/demo)** &nbsp;·&nbsp; **[Rule reference with code examples](https://plc-linter.com/rules)**

**[Donate to PLC Lint Community](https://app.lava.top/452483648?donate=open)** · Voluntary donations support development of the free toolkit.

This is the report on the known-bad project bundled in [`examples/`](examples/), and every
finding on it is listed there, so you can check the tool against a known answer before
you point it at anything of your own:

![PLC Lint report on the bundled known-bad project](examples/report.png)

The same run in a terminal, if you prefer the console:

```
  project   (synthetic_bugs.xml)
  ──────────────────────────────────────────────────────────────────
  0/100   10 · 12 · 13   POU 7

  CRITICAL (10)
    • CFC: division by a literal zero  [CfcDiv]
      the divisor of the DIV block is wired to a literal 0 → a guaranteed division by zero
      → Wire a variable/setpoint into the divisor input instead of the literal 0; usually
        a debug stub left behind.
```

---

## Community and Engineering

**PLC Lint Community** is the free, MIT-licensed toolkit in this repository. Use all analysis rules locally through the CLI, Windows executable, MCP or GitHub Actions. No subscription is required for these tools.

**[PLC Lint Engineering](https://plc-linter.com/second-opinion)** is a separate paid review by an engineer. Get a written assessment of findings, priorities and questions to resolve before handover. Scope and material transfer are agreed before work. This service does not certify safety or replace commissioning.

The website also offers optional Pro and Team account features. Engineering review is purchased separately.

## What it catches

Real findings from 8 real boiler-house projects (CODESYS 3.5 SP17, scores 62–86/100):

| Class | Example | Why the compiler misses it |
|---|---|---|
| Uncalled timer/trigger | `TOF` whose `.Q` is used but the block is never called | valid syntax, dead behavior |
| Setpoint truncation | `REAL_TO_TIME(x) * 1000` | truncates before the multiply |
| Divide by zero | `10 / iAlarm` where `iAlarm` can be 0 | runtime fault, not compile-time |
| Unreachable branch | broken `IF/ELSIF` thresholds | logic bug, compiles fine |
| Watchdog disabled | `Watchdog Enabled="false"` on every task | config, not code |
| Copy-paste rungs | renamed duplicate control loops | structural, invisible to `diff` |

Plus hygiene: magic numbers, dead POUs, bloated routines, missing comments,
naming-standard profiles, device/IO-mapping summary.

**All 60 rules, with what each one reads and how to fix it: [RULES.md](RULES.md).**
Each rule also has its own page with a bad and a fixed code example: [plc-linter.com/rules](https://plc-linter.com/rules).
A known-bad project you can upload yourself, with every expected finding listed:
[examples/](examples/).

## What it eats

Any **PLCopenXML** export (`tc6_0200`, PLCopen TC6, the vendor-neutral
IEC 61131-3 format):

- **CODESYS 3.5** (`Project → Export PLCopenXML`)
- **TwinCAT3** (Beckhoff: same engine, same namespace)
- **WAGO e!COCKPIT, Schneider EcoStruxure Machine Expert, OWEN, Weintek** and
  the 500+ environments built on the CODESYS 3.5 runtime

And, locally, a **CODESYS ExportFile** (`.export`, `Project → Export`). That format carries
what PLCopenXML leaves out: the device tree and the visualisation. Every program rule
works there too, plus five checks that no analyser does, because every analyser reads ST:

| Finding | What it means on site |
|---|---|
| sensor type cleared on a wired channel | the channel is not digitised and the variable stays at zero, and for an outdoor sensor zero reads as a plausible 0 °C |
| output bound, signal type not selected | the command goes nowhere, the actuator does not move |
| module excluded from polling | a whole cabinet of signals is dead while the program keeps stale values |
| one variable under two captions | a copied element kept its neighbour's binding: "pump 2" shows pump 1 |
| caption number ≠ variable index | "Boiler 3" next to `alarm_kotel[2]` |

Both ways CODESYS stores program text in an `.export` are read: line by line, and as one
block, as CODESYS 3.5.10 and the environments built on it write it. A file whose program
texts could not be read gets a plain "no program was read" instead of a report: an empty
analysis never shows up as a clean score.

The task configuration is laid out differently in an export, so the watchdog and
duplicate-Modbus-address rules stay silent there, so run the PLCopenXML export too if you
need those. How the format is parsed, and the three things that cost time:
[docs/export-format.md](docs/export-format.md).

## CODESYS 4: device projects and source libraries

CODESYS 4 keeps a project as a folder of text files in git, and it has no static analysis
of its own yet. PLC Lint reads that folder directly, with no export step:

```
python cli.py MathKit.fbslib      # source library
python cli.py Machine.fbsdev      # one project
python cli.py Plant.fbsws         # every project of a workspace
python cli.py .                   # a repository: .fbsdev folders are found recursively
```

All rules run on it. Structured Text is read as is, and Ladder networks are translated
into the equivalent ST (contacts in series and in parallel, negated and edge contacts,
coils, set/reset, blocks with EN/ENO, jumps, ST blocks), so the logic rules see the rungs and not
only the names. Task configuration and the device come from the project's JSON files.
[CODESYS 4 documents the watchdog task as unavailable](https://content.helpme-codesys.com/en/CODESYS%204/_c4_obj_taskconfiguration_json.html),
so its configuration is read without a finding.
One rule exists only for this format: a variable that is
used but declared nowhere, which CODESYS 4 would refuse to build. Findings point at the
source file and line, e.g. `Application.iecapp^/PLC_PRG.prg.st:12`, so in GitHub Actions
they land as annotations on the right line.

Methods, actions and properties of a POU, global variable lists in a namespace,
interfaces, structures, unions and aliases are all read, and so are ST blocks inside a
Ladder network. Not read yet, and listed in the report as such instead of being skipped
silently: a property written in Ladder. Synthetic
projects with every expected finding: [`examples/c4/`](examples/c4/).
Among them is a realistic heating substation written for CODESYS 4 and built with its
compiler: weather-compensated heating with a return limit, a duty/standby pump pair, hot
water and Ladder make-up control. `itp_clean` is the working program (no code findings),
`itp_bugs` is the same program with nine typical mistakes; [`tests/c4_itp.py`](tests/c4_itp.py)
lists which six the linter catches. The examples also include two process-logic defects and a
disabled watchdog setting. More:
[plc-linter.com/codesys-4](https://plc-linter.com/codesys-4).

Source library folders (.fbslib) are supported, including ST functions and reading nested methods. See the [coverage limits and reproducible checks](docs/codesys-source-libraries.md), especially the limited structural analysis of nested bodies. Public library POUs are not flagged as dead code. Referenced dependencies are not analyzed automatically. A mixed .fbsws is checked in full, and missing members stop the check. MCP returns projects[] for workspaces with multiple members.

## Run it on your own machine

Your customer's export is their intellectual property, and sending it to somebody else's
server is rarely your call: it is company policy, or a clause in the NDA. So don't.

**Windows, no Python:** download `plc-lint.exe` from
[Releases](https://github.com/caspershes/plc-lint/releases/latest), drag your `.xml` or
`.export` onto it. An HTML report appears next to the file and opens in your browser.
Windows has not seen this binary before and it is not code-signed, so SmartScreen will say
"unknown publisher", so pick "More info" → "Run anyway", or run it from a terminal.

**Anywhere with Python 3.9+:** no dependencies, the engine is standard library only.

**No network calls at all**, and that is enforced by a test rather than by a promise:
[`tests/cli_local.py`](tests/cli_local.py) runs the whole analysis with `socket` replaced
by one that raises.

```
python cli.py project.xml                # report in the console + HTML next to the file
python cli.py project.export             # programs + device parameters + screen bindings
python cli.py exports/ --no-html         # a whole folder at once
python cli.py p.xml --json > report.json # machine-readable, for a build pipeline
python cli.py p.xml --fail-on high       # exit code 1 if there are high-severity findings
python cli.py p.xml --profile heating    # optional rule profiles: heating, plcopen-naming
```

### Check again after saving

Run PLC Lint with `--watch` to check a CODESYS 4 project folder or library,
or a single `.export` or PLCopen XML file, whenever it changes:

```powershell
.\plc-lint.exe "C:\Projects\Plant.fbsdev" --watch --open
```

From source, use `python cli.py` in place of the executable. PLC Lint checks the
input once at startup and again after the files settle, updating one HTML report
beside the input. `--open` opens that report once. Refresh the browser to see
later results. Use `--html PATH` for a different report path and Ctrl+C to stop.
For CODESYS 3.5, save a fresh export to the same path to trigger the next check.

### Open CODESYS 4 with local checks

Place `Open CODESYS 4 with PLC Lint.cmd` next to `plc-lint.exe`, double-click it
and select one `.fbsdev` or `.fbslib` folder. This opens a local CODESYS 4 session
and starts the watcher. If CODESYS 4 is installed in a custom location, select
its `c4-cli.exe` when prompted. Close the PLC Lint console or press Ctrl+C to stop watching.

```powershell
.\plc-lint.exe "C:\Projects\Plant.fbsdev" --codesys --open
```

In the terminal you can also supply `--c4-cli PATH` and `--baseline PATH`.

### Review only new findings

Point `--baseline` at an accepted version of the same project in the same format.
The default HTML report is `Plant-new-findings.html`, and `--fail-on` applies
to the new findings. Omit `--watch` for a one-time comparison.

```powershell
.\plc-lint.exe "C:\Projects\Plant.fbsdev" --baseline "C:\Accepted\Plant.fbsdev" --watch --open
```

Both versions use the current rule profiles. The accepted version is analyzed
once at startup. Restart when you want to use a different baseline. Findings
are matched by rule, project-relative source, object and code snippet (or detail
for findings without a snippet). Moving a statement to a different line alone
does not make it new.

A full local report uses the same 60 rules and engine as the hosted analysis. What the
hosted version adds: sharing a link, history across builds, diffs between two exports,
the acceptance protocol and the signed certificate. What only the local version does:
`.export`, the same rules plus the five device-and-visualisation checks above. A 30 MB
export does not belong in a browser upload, and that file is the one you are least likely
to be allowed to send anywhere.

## In CI

For CODESYS 4, use the [Compile and Lint workflow template](examples/ci/README.md)
to run the CODESYS compiler and PLC Lint as separate steps for a device project
or source library.

If your PLC project lives in git, the export can be checked on every push. There's a
GitHub Action in this repository:

```yaml
- uses: actions/checkout@v4
- uses: caspershes/plc-lint@v1
  with:
    path: exports/          # files, globs or a directory
    fail-on: high           # break the build on high-severity findings
```

The results land on the job summary page as a table, high-severity findings become
annotations, and the run is still entirely local: the analyzer runs on the runner and
makes no network calls.

| input | default | |
|---|---|---|
| `path` | `.` | files, globs or directories (space-separated) |
| `fail-on` | `high` | `high` / `medium` / `low` / `none` |
| `profile` | — | `heating`, `plcopen-naming` (comma-separated) |
| `lang` | `en` | `en` or `ru` |
| `html` | `false` | also produce HTML reports and upload them as an artifact |

Outputs: `score`, `high`, `medium`, `low`, `files`, `json`, so you can gate a merge on
the score rather than on severity:

```yaml
- id: lint
  uses: caspershes/plc-lint@v1
  with: { path: exports/, fail-on: none }
- run: test "${{ steps.lint.outputs.score }}" -ge 70
```

Without GitHub, the exit code does the same job anywhere:

```yaml
- run: python cli.py exports/*.xml --fail-on high --no-html
```

## Use with AI assistants (MCP)

An AI assistant writes Structured Text with the same mistakes a person makes: a timer
declared and never called, a division by zero, an index one past the end of the array.
The compiler accepts it, so the assistant never finds out. `mcp_server.py` lets it check
its own code: it is a [Model Context Protocol](https://modelcontextprotocol.io) server over
stdio, standard library only, and it makes no network calls
([`tests/mcp_server.py`](tests/mcp_server.py) runs the whole exchange with `socket`
replaced by one that raises).

| tool | input | returns |
|---|---|---|
| `lint_file` | path to a PLCopen XML file, a CODESYS `.export` file or a CODESYS 4 `.fbsdev` folder | findings as JSON: rule, severity, POU, line, fix steps, rule page link |
| `lint_st` | a piece of Structured Text: whole POUs or a program body | the same, line numbers counted from the start of each POU body |
| `list_rules` | | every rule with id, severity and title |
| `explain_rule` | a rule id | what it checks, how to fix, link to its page on plc-linter.com |

Code from an assistant also carries habits from other languages, and `lint_st` checks for
them: `!=`, `==`, `&&`, `x += 1`, a `#` comment, `5s` without `T#`, `ELSE IF`, a `VAR`
block in the middle of the code, names the snippet never declares, a REAL stored in an INT,
a BOOL in arithmetic, strings joined with `+`, `POW` instead of `EXPT`. On a set of 21
typical slips ([`tools/ai_corpus.py`](tools/ai_corpus.py)) the CODESYS 4 compiler rejects
16, and `lint_st` flags all 16 before the code reaches the IDE. Three more compile but are
wrong (a timer read but never called, a loop past the array end, an integer division
stored in a REAL), and it flags all three ([`tests/ai_corpus.py`](tests/ai_corpus.py)).
On 22 real project exports (not public: they belong to customers) these checks find
nothing, because code that compiles never contains them.

It speaks MCP revision 2026-07-28 and the earlier revisions with the `initialize`
handshake. `PLC_LINT_LANG=ru` switches findings to Russian.

It is also listed in the [official MCP Registry](https://registry.modelcontextprotocol.io) as
`io.github.caspershes/plc-lint`, and each release carries a one-click bundle for Claude
Desktop: [`plc-lint-mcp.mcpb`](https://github.com/caspershes/plc-lint/releases/latest).

**Claude Code**

```
claude mcp add plc-lint -- python3 /path/to/plc-lint/mcp_server.py
```

**Claude Desktop** (`claude_desktop_config.json`) **or Cursor** (`.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "plc-lint": {
      "command": "python3",
      "args": ["/path/to/plc-lint/mcp_server.py"]
    }
  }
}
```

Using CODESYS 4? It has no static analysis of its own yet; see
[plc-linter.com/codesys-4](https://plc-linter.com/codesys-4).

## What's in this repository

| | |
|---|---|
| `engine.py` | the analyzer: parser + all 60 rules |
| `i18n.py` | rule titles, explanations and fixes (EN/RU) |
| `cli.py` | local runner: console + HTML + JSON |
| `c4_project.py` | reader for CODESYS 4 project folders (`.fbsdev`, `.fbsws`) |
| `mcp_server.py` | MCP server: lets an AI assistant lint its own code |
| `action.yml` | GitHub Action: the same analysis inside a CI pipeline |
| `ci/summary.py` | turns the JSON report into the Actions job summary |
| `tests/cli_local.py` | proves the local run never touches the network |
| `tests/mcp_server.py`, `tests/c4_project.py` | the MCP exchange (offline too) and the CODESYS 4 reader |
| `examples/` | a known-bad project with every expected finding listed |
| `RULES.md` | the full rule reference, generated from the engine |

MIT licensed. Fork it, vendor it, wire it into your own pipeline.

## Honest limits (because trust is the whole point)

- **ST** is analyzed line-by-line.
- **CODESYS 4 Ladder** is translated into ST, so its logic is analyzed like ST.
- **Graphical languages in PLCopenXML exports (CFC/LD/FBD/SFC)** are covered by **name occurrence** plus
  a couple of precise graph checks (literal-0 divisor in DIV/MOD). Graphical
  **logic is not analyzed**, and the report says so, per project.
- It's **static analysis**. It does **not** replace commissioning, FAT, or checking
  logic against the spec. It catches classes of mistakes; it doesn't prove correctness.

## The certificate

A paid tier turns a report into a **verified quality certificate** (PDF) with a public
`/verify/<token>` link and an embeddable badge, for handovers and FAT packages.
The analysis and the full report are always free.

## Feedback wanted

False positives especially. If it's noisy on your project, that's what gets tuned.
Open an issue with the rule + a minimal snippet (no proprietary code needed), or use
the in-app feedback form.

---

🇷🇺 **Русская версия:** [plc-linter.ru](https://plc-linter.ru)
