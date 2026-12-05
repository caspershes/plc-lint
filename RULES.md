# PLC Lint rule reference

**60 checks.** Each entry says what it reads and how to fix it, and links to its page with a bad and a fixed code example. All pages: [plc-linter.com/rules](https://plc-linter.com/rules). Run the checks on your own export at [plc-linter.com](https://plc-linter.com), or on the [example project](examples/).

Severity: 🔴 high · 🟠 medium · ⚪ low.


## 🔴 High (27)

### `always-false-condition` · Condition can never be true
**Reads:** A condition that becomes identically false (or identically true) once same-scan assignments are substituted. The classic shape: one program derives a command from a sensor, another checks the alarm “command present but sensor absent”, and substitution turns it into `NOT X AND X`, i.e. FALSE for any X. The alarm physically cannot fire: it is listed in the log, but there is no protection. The eye does not catch it because the assignment and the check live in different POUs, with the PLC_PRG call order between them. The rule substitutes only what is known for certain within the scan: the assignment must cover every execution path, and the source program must be called earlier. If a variable is assigned in several branches, every value is substituted and the rule fires only when the result is constant for all of them.

**Example and details:** https://plc-linter.com/rules/always-false-condition

**Fix:**
- Take the command from a source other than the signal being checked: the alarm “command present, sensor absent” only works when the command does not contain that sensor as a factor.
- Check the intermediate variable as well, not just the final expression: the same defect came back a second time in the same place through a one-line edit of the source.

### `array-bounds` · Array index out of bounds
**Reads:** A constant index falls outside the declared ARRAY[lo..hi] bounds, so reaching this line reads or writes memory that isn't yours. Without active implicit checks the runtime won't intercept it. Checked for one-dimensional arrays with numeric bounds: a literal index, and an index of the form `i`, `i ± k` inside a FOR loop with numeric bounds (the last pass of the loop runs past the array).

**Example and details:** https://plc-linter.com/rules/array-bounds

**Fix:**
- Bring the index into the declared range or widen the array bounds.
- Check before access: `IF idx >= LO AND idx <= HI THEN arr[idx] … END_IF`

### `broken-implicit-check` · Implicit check does not protect
**Reads:** An implicit check function (Check…) exists, but its protective logic is gutted: an empty body, or the check (divisor=0 / bounds) removed. The runtime calls it, but it catches nothing, which is a false sense of safety, more dangerous than its absence.

**Example and details:** https://plc-linter.com/rules/broken-implicit-check

**Fix:**
- Restore the protective logic: `CheckDivReal` must test `IF divisor = 0 THEN … := 1;`
- `CheckBounds`/`CheckRange…` must clamp the value to `lower..upper`. Compare with the default CODESYS implementation.

### `cfc-div-zero` · CFC: division by a literal zero
**Reads:** In graphical code (CFC/FBD) the divisor of a DIV/MOD block is wired to a literal constant 0, which is a runtime exception when the block executes. Checked against the connection graph.

**Example and details:** https://plc-linter.com/rules/cfc-div-zero

**Fix:**
- Wire a variable/setpoint into the divisor input instead of the literal 0; it is usually a debug stub left behind.
- If the divisor can go to zero at runtime, pick a safe value before DIV/MOD (a SEL on a compare-with-0).

### `channel-output-off` · Module output left unconfigured
**Reads:** A module output is bound to a variable, but no output signal type is selected. The program writes to the variable, the value reaches the channel and stops there: the DAC produces neither 4…20 mA nor 0…10 V. From the outside it looks like a faulty actuator: the valve does not move, the drive does not respond, while the program is correct.

**Example and details:** https://plc-linter.com/rules/channel-output-off

**Fix:**
- Set the output signal type on the channel (4…20 mA or 0…10 V) to match what the actuator accepts.
- If the output is unused, drop the variable binding so the project does not keep a command that goes nowhere.

### `channel-sensor-off` · Sensor type cleared on a wired channel
**Reads:** A module channel is wired to an IEC variable, but no sensor type is selected on it. The channel is not digitised: the variable stays at zero whatever the input. The trouble is that zero is plausible: for an outdoor sensor it reads as "0 °C outside", the weather-compensated curve immediately computes the wrong setpoint, and the commissioning engineer goes looking for the bug in the code. None of this is visible in ST, where the variable is declared and read as usual; the setting lives in the device parameters. A module usually has more free inputs than wired ones, and for those "off" is the correct setting, so the rule only looks at channels whose VALUE is bound to a variable (a status code is bound on free inputs too, and by that measure every input would look wired).

**Example and details:** https://plc-linter.com/rules/channel-sensor-off

**Fix:**
- Select the sensor type for the channel in the device parameters: the one physically connected (Pt100, Pt1000, 4…20 mA).
- If the input really is unused, remove the variable binding from the channel: "off" then becomes an honest setting and the rule goes quiet.

### `div-by-zero` · Division by a literal zero
**Reads:** Division or MOD by a literal zero is a guaranteed runtime exception (division by zero) whenever this line is reached.

**Example and details:** https://plc-linter.com/rules/div-by-zero

**Fix:**
- Remove the division by 0; it is probably a typo in the divisor.
- If the divisor can be zero dynamically, guard it: `IF d <> 0 THEN r := x / d; END_IF`

### `edge-lost-in-own-branch` · An edge input never sees the drop, so only the first event counts
**Reads:** An edge input, on R_TRIG, F_TRIG and on the counting input of CTU/CTUD, is compared with what the FB saw at its previous call. If it is only called inside a branch whose condition requires that same input, it never witnesses the input going down: at that moment the branch does not execute. Its internal memory stays latched, and every later rise no longer counts as an edge. Measured on a scan emulator: a detector produced one pulse out of ten transitions, and a CTU counted 1 against a preset of 5. The trap is that the FIRST edge works normally, so a quick check on site (press it, it fires) shows nothing; the defect appears from the second time on.

**Example and details:** https://plc-linter.com/rules/edge-lost-in-own-branch

**Fix:**
- Call the FB unconditionally and pass the condition to its input: `r(CLK := v);` outside the branch, and keep only the actions on `r.Q` inside.
- Test it twice in a row on site: the first pulse always works, the defect shows from the second.

### `family-gap` · Channel never written: a gap in the family
**Reads:** A field is declared for every channel in a family (boilers 1–4, pumps 1–3) and used by all of them but exactly one, where it is never written. The usual cause: the block was copied from a neighbouring channel and left unfinished. The compiler stays silent: the variable exists and the type is right, nobody just writes to it. On site this shows up as “boiler 4 never reports alarms” while the other three work, and it never reproduces on the bench. The rule relies on declarations: if the field is not declared for that channel, it is different hardware rather than a gap, and nothing is reported.

**Example and details:** https://plc-linter.com/rules/family-gap

**Fix:**
- Check that channel's block: an assignment was most likely copied from the neighbour and kept its indexes: `gvl.kotel_3_alarms3 := ...` instead of `gvl.kotel_4_alarms3 := ...`.
- If the field genuinely does not apply to that channel (no such hardware), drop its declaration. The rule goes quiet and the GVL loses a dead variable.

### `fb-call-overwritten` · A second call to the instance overwrites the first
**Reads:** A stateful FB instance, a timer or an edge detector, holds a single state. Two calls in a row within the same branch with different inputs mean that within one scan the timer sees an input change that never happened in the process: the second call immediately overwrites the state left by the first, while the code looks like two live calls. Two legitimate patterns are left alone. Calls in MUTUALLY EXCLUSIVE branches: start the timer in one branch, reset it via `IN := FALSE` in the other (seven times in our corpus). And a restart within one scan: `t(IN := FALSE); t(IN := TRUE, PT := …);`, where the first call clears ET and Q and the second starts counting afresh. The rule only fires when both calls sit on the same path, run in the same scan, and the first one is not a reset.

**Example and details:** https://plc-linter.com/rules/fb-call-overwritten

**Fix:**
- Keep a single call and make the input an expression: `t(IN := a AND NOT b, PT := …);`.
- If a reset is needed, put the calls in mutually exclusive branches so exactly one runs per scan.

### `fb-preset-missing` · The instance has no preset anywhere
**Reads:** A preset, PT on a timer and PV on a counter, can be set in three ways: as a call argument, by assigning the field `t.PT := …`, or as an initial value in the declaration. If it is set nowhere, PT stays at zero and the output appears in the same scan in which the input went up. The code looks right: the call is there, the output is read, the delay is not. It differs from `timer-zero-pt` in that there the zero is written explicitly, while here the preset is simply missing, which is harder to spot by eye.

**Example and details:** https://plc-linter.com/rules/fb-preset-missing

**Fix:**
- Set the preset in the call: `t(IN := v, PT := T#5S);` so it is visible next to the run condition.
- If the preset comes from the HMI, assign the field before the call and make sure the variable is not left at zero on first start.

### `foreign-syntax` · Another language's syntax: CODESYS will not compile it
**Reads:** Constructs from other languages that ST does not have: `!=` and `==` instead of `<>` and `=`, `&&` and `||` instead of AND and OR, `x += 1`, a `#` comment, a time `5s` without `T#`, `RETURN` with a value, `ELSE IF` instead of `ELSIF`, an IF or WHILE condition without THEN or DO. AI assistants write like this, and so do people coming from C or Python. CODESYS does not compile such code, so it never appears in an export of a working project: the rule is for snippets checked before they reach the IDE, for example through the MCP server. Every pattern was confirmed with the CODESYS 4 compiler, and on real exports the rule finds nothing.

**Example and details:** https://plc-linter.com/rules/foreign-syntax

**Fix:**
- Replace the construct with its ST form (the finding says which).
- If an AI assistant wrote the code, ask it to follow IEC 61131-3 ST: `<>`, `=`, AND/OR, `x := x + 1`, `//` or `(* *)`, `T#5S`, ELSIF.

### `heating-ai-no-range-check` · Analog input without a plausibility check
**Reads:** A value coming from an analog input (or a raw register) is never compared against a range anywhere in the project. On a broken or shorted sensor the input returns an extreme value and it travels into the controller as valid data: a broken Pt1000 reads as 0 °C and the valve opens fully. Inputs are taken from the device tree (nothing assigns them in code; the runtime does). A check means either a range comparison anywhere in the project or a read of the module's own channel error code (`error_analog_code` and the like). The latter is in fact stronger: a broken or shorted sensor is caught by the hardware. If plausibility is handled in a way static analysis cannot see (the HMI), verify before treating this as a defect.

**Example and details:** https://plc-linter.com/rules/heating-ai-no-range-check

**Fix:**
- Compare the value with the sensor's physical range right after scaling: `IF T_out < -50.0 OR T_out > 150.0 THEN bSensorFault := TRUE; END_IF`
- While the reading is invalid, substitute a safe value (the last valid one, or a setpoint) instead of the raw one. A frozen plant usually starts with “0 °C outside”.
- If plausibility is handled by a separate alarm FB or by the HMI, the rule cannot see it; disable it in /rules or mark it as noisy.

### `infinite-loop` · Infinite loop with no exit
**Reads:** WHILE TRUE / REPEAT … UNTIL FALSE with no EXIT or RETURN inside: the scan never finishes: the task blocks and the watchdog fires (and if the watchdog is off, the controller stalls). In a PLC, long processing is spread across scans, not spun in a loop.

**Example and details:** https://plc-linter.com/rules/infinite-loop

**Fix:**
- Add an exit condition and `EXIT`, or bound it with an iteration counter.
- Split heavy processing across scans: an infinite loop trips the task watchdog.

### `modbus-address-duplicate` · Duplicate Modbus address on modules
**Reads:** Two or more modules are assigned the same Modbus address (IP:port#unit), which is a conflict on the bus: their exchange will be incorrect. Checked against leaf I/O modules.

**Example and details:** https://plc-linter.com/rules/modbus-address-duplicate

**Fix:**
- Assign each module a unique address (IP or Unit-ID) in the device configuration.
- Cross-check the network address map: an address must be unique on one bus.

### `module-disabled` · Module excluded from polling
**Reads:** The module carries the "exclude from polling" flag. The controller does not poll it at all: inputs are not refreshed, outputs are not driven, and every linked variable keeps the value it had when polling stopped. The flag is usually set during commissioning to silence a missing-module error and then never cleared, and a whole cabinet of signals is quietly dead while the program works with stale values and never complains.

**Example and details:** https://plc-linter.com/rules/module-disabled

**Fix:**
- Clear the "exclude from polling" flag if the cabinet is assembled and the module is in place.
- If the module is physically absent, delete it from the device tree together with its bindings: a described but disabled module leaves variables in the program that nobody refreshes.

### `overwritten-later` · A stop set in one program is undone by another
**Reads:** Program P1 writes a flag (most often it drops a start or permit: `run := FALSE` on maintenance or an alarm), and program P2, called later in the same cycle, writes the same flag unconditionally or in every IF/ELSE branch, with nothing reading it in between. Only the second write reaches the outputs and the next cycle, so the stop from P1 has no effect. Each program is correct on its own; the fault is in the call order, so neither the compiler nor line-by-line checks see it. The order comes from the task configuration and from program calls; different tasks are not compared. Not a finding: when everything P2 takes the new value from is cleared in the same P1 branch (an alarm drops both the local and the remote start), or when the same write under the same condition is repeated later. Only BOOL flags are checked. Severity is high when the condition or the flag name is about an alarm or a stop, otherwise medium. A mode flag that the later program simply copies from an external command (a panel word or a Modbus register the code never writes) is not reported: the panel itself clears such a flag. Overwriting an alarm or a stop is always reported.

**Example and details:** https://plc-linter.com/rules/overwritten-later

**Fix:**
- Decide which write is the master one and make it the last in the cycle: move the stop (`IF remont THEN run := FALSE; END_IF`) to the end of the program that writes the flag later, or repeat it there.
- Or write the flag in one place: let P2 compute the result taking the P1 condition into account (`run := RunRemote AND NOT remont;`), and let P1 only set the condition.

### `param-channel-mismatch` · Channel parameter fed from another channel
**Reads:** In a function block call the parameter name refers to one channel while the value comes from another: `bPump2_Fault := gvl.alarm_nasos_CO1`. The rule fires only when channel numbering is proven within the same call, that is, consistent pairs exist for at least two channels. The consequence is quiet and dangerous: a faulty pump is treated as healthy and picked for duty, the interlock never fires, and the log looks perfectly normal.

**Example and details:** https://plc-linter.com/rules/param-channel-mismatch

**Fix:**
- Fix the index in the value: `bPump2_Fault := gvl.alarm_nasos_CO2`.
- Repeated per-channel calls are better folded into a loop over an array (`FOR i := 1 TO 3 DO fb[i](...)`), and then there is nothing left to renumber.

### `self-enable` · Command depends on its own feedback
**Reads:** A start command is derived from a function block output that is computed from its own input within the same scan, while that input is fed with the equipment's own feedback: pump rotation, valve position, “unit running”. The result is a deadlock: the equipment is stopped, so there is no permission, so there is no command, so it stays stopped. The loop never starts, and on a bench with the drive spun by hand everything looks fine. The phrase “within the same scan” is what matters: an output that depends on the input through memory (a start counter, a timer, an edge trigger) is perfectly legitimate in the command chain, and the rule leaves it alone.

**Example and details:** https://plc-linter.com/rules/self-enable

**Fix:**
- Feed the STATE output into the command instead of a permission output that contains the input itself: `NOT bProtBlocked1` rather than `bStartAllow`. The protection keeps working, and the start-count lockout is unaffected.
- Check what is wired to the block input: the start command and the running feedback are different signals, and swapping one for the other only shows up on site.

### `timer-off-delay-in-own-branch` · Off-delay is not called when it should be counting
**Reads:** An off-delay counts while its input is DOWN: drop the command, the delay runs, the output goes off after the setpoint. If the timer is only called inside a branch whose condition requires that same input, then at the moment the command is dropped the branch does not execute, there is no call, and the accumulated time stays at zero. The delay never ends and the equipment never stops. For an on-delay the same code is correct, since it is meant to count while the condition holds, so the rule looks only at TOF and TONOF. Found by enumerating combinations and confirmed with a scan emulator: the accumulated time stayed at zero under every input behaviour tried.

**Example and details:** https://plc-linter.com/rules/timer-off-delay-in-own-branch

**Fix:**
- Call the timer unconditionally and pass the condition to its input: put `t(IN := v, PT := …);` outside the branch and keep the branch for the actions.
- Test the stop, not the start: starting works correctly in this code, and the defect only shows at shutdown.

### `timer-rearmed-by-own-branch` · Off-delay never expires
**Reads:** The mirror case of the previous rule, and worse in its consequences. An off-delay (TOF) counts while its input stays FALSE: drop the command, the delay runs, the output goes off after the setpoint. If the input is re-armed to TRUE on every path further down the same branch, the count restarts every scan, the output never goes off, and the equipment never stops: the pump keeps coasting, the purge never ends, the fan stays on. An on-delay defect takes the delay away; this one takes the shutdown away. The rule tells the types apart: for TON the defect is clearing the input, for TOF re-arming it, and TP and BLINK are left alone entirely, because there the input acts as an edge and has nothing to do with the delay.

**Example and details:** https://plc-linter.com/rules/timer-rearmed-by-own-branch

**Fix:**
- Drop the command once and do not re-assert it in the same branch: an off-delay only counts while its input stays dropped.
- Test the stop, not the start: the defect only shows at shutdown, and on site it looks like equipment ignoring the stop command.

### `timer-reset-by-own-condition` · Timer cleared by its own run condition
**Reads:** A timer counts on a variable that is cleared on every path further down the same branch. Scan N: the input is TRUE, counting starts, the variable is dropped. Scan N+1: the input is already FALSE, the timer is reset together with the accumulated time, and the condition that was waiting for the delay is open. The pause lasts one task cycle instead of the setpoint. On a live site that was 0.01 s against the 30 s configured. The code compiles, reads as correct, the setpoint is on the screen, the operator adjusts it, and it changes nothing. The rule looks at the branch tree, not at adjacent lines: a reset under a condition (`IF T.Q THEN V := FALSE`) is the normal one-shot pattern, the timer does complete its delay, and such code is left alone.

**Example and details:** https://plc-linter.com/rules/timer-reset-by-own-condition

**Fix:**
- Take the timer input from OUTSIDE the branch the timer gates: `pause(IN := run_both, PT := …); run_2 := pause.Q;`. The branch then cannot clear the timer's own count even by accident, and usually the whole IF turns out to be unnecessary.
- If there is no external signal, separate “what we time” from “what we clear”: arm the timer from a dedicated hold flag (`switching`) that is set when the switchover starts and cleared on `T.Q`, and feed the run condition from that flag.
- Verify the delay on site by measurement, not by reading the code: a pause like this expires in one task cycle, and on the screen it looks like an instant switchover at any setpoint.

### `type-mismatch` · Incompatible types: CODESYS will not compile it
**Reads:** ST does not convert types on its own: a REAL goes into an integer variable through REAL_TO_INT or TRUNC, a BOOL into a count through BOOL_TO_INT, strings are joined with CONCAT, and a power is EXPT, not POW. AI assistants slip here, and so do people coming from C or Python, where this works silently. CODESYS does not compile such code, so it never appears in an export of a working project: the rule is for snippets checked before they reach the IDE, for example through the MCP server. Only expressions where every operand's type is known are checked; on real exports the rule finds nothing.

**Example and details:** https://plc-linter.com/rules/type-mismatch

**Fix:**
- Add the explicit conversion or the ST function (the finding says which): REAL_TO_INT, TRUNC, BOOL_TO_INT, CONCAT, EXPT.

### `uncalled-timer` · Uncalled timer/trigger
**Reads:** A timer/trigger instance is read (.Q/.ET) or written (.IN), but the FB itself is never called name(...), so it never ticks, the output stays in its initial state.

**Example and details:** https://plc-linter.com/rules/uncalled-timer

**Fix:**
- Call the timer every scan before reading its output: `tmr(IN := cond, PT := T#5S); IF tmr.Q THEN …`

### `undeclared-global` · Global name typo (gvl.*)
**Reads:** A gvl.<name> reference has no declaration in the GVL, almost always a typo; the variable is silently created or the code won't compile.

**Example and details:** https://plc-linter.com/rules/undeclared-global

**Fix:**
- Check the spelling against the GVL declaration (case, underscores, digits).
- If the variable is really needed, add it to the GVL with a type and a comment.

### `undeclared-variable` · Undeclared variable
**Reads:** A variable is used in a POU body but is declared neither in that POU nor among the project POUs and types. A CODESYS 3 export with such a name cannot exist, because the project does not compile. A CODESYS 4 project, though, is a folder of files under git, and an unbuilt change slips into the repository easily: a misspelled name, a forgotten declaration, an LD contact wired to a signal that does not exist. The rule runs on CODESYS 4 projects (.fbsdev) only. If the project contains objects whose format is not supported yet (for example, global variable lists), the check is skipped entirely to avoid false findings, and the report says so.

**Example and details:** https://plc-linter.com/rules/undeclared-variable

**Fix:**
- Check the spelling against the declaration: case does not matter, underscores and digits do.
- If the variable is needed, declare it in a VAR block of the POU with a type and a comment.
- Build the application with `c4-cli bootapp compile` in CI before the check: the compiler confirms the finding with its own error.

### `unreachable-branch` · Unreachable IF/ELSIF branch
**Reads:** IF x<T … ELSIF x>=T …: the second branch covers the whole remaining range, so the following ELSIF branches never execute (a classic weather-curve mistake).

**Example and details:** https://plc-linter.com/rules/unreachable-branch

**Fix:**
- Order the thresholds ascending with non-overlapping ranges: `IF x < T1 THEN … ELSIF x < T2 THEN … ELSE …`
- Replace the ELSIF chain with an array of curve points and interpolation.


## 🟠 Medium (23)

### `array-write-overlap` · Two POUs write the same array cells
**Reads:** A shared exchange array (HMI registers, Modbus, SCADA) is filled by several POUs, each with its own part. The rule collects the cells every POU writes by literal index and looks for overlaps between different POUs. The width of pointer writes is taken into account: if a function receives `ADR(A[k])` in series with a step of 2, it writes two words and `A[k+1]` is taken too. Direct writes `A[k] :=` from two POUs are not a finding on their own (that is often deliberate: initialisation versus operation, different modes), so a pointer write must be part of the overlap. The consequence: whichever runs later in the scan wins, the other POU's value never reaches the receiver, and the screen shows garbage instead of outputs or run times.

**Example and details:** https://plc-linter.com/rules/array-write-overlap

**Fix:**
- Separate the addresses: every value in the exchange table needs its own cell, and a two-word value takes two.
- If two POUs really take turns writing the cell, keep a single writer and give the other one a flag or a separate variable.

### `buffer-window-overrun` · Buffer window shifted but size unchanged
**Reads:** An exchange block (Modbus slave, serial port, file write) is given the start of a memory area and its size. If the start is shifted (`ADR(a) + 2` or `ADR(a[k])` with k above the lower bound) while the size stays the full `SIZEOF(a)`, the window runs past the end of the array by exactly the shift. Reading the last registers returns a neighbouring variable's contents, and a master write (Modbus functions 6/16) corrupts it; which variable depends on how the linker laid out memory. The compiler does not catch it, as both arguments are type-correct. The mistake usually appears when the first register is shifted to match the HMI map and the size is forgotten.

**Example and details:** https://plc-linter.com/rules/buffer-window-overrun

**Fix:**
- Reduce the size by the shift: `BufSize := SIZEOF(a) - 2` (shift in bytes), or declare the array to match the window.
- Check the HMI or master register map: the last register it accesses must lie inside the array.

### `case-without-else` · CASE without an ELSE branch (no default)
**Reads:** CASE without an ELSE branch: if the selector takes a value not among the labels, nothing runs: a silent skip (a common state-machine bug). The rule stays quiet when an unhandled value cannot appear: the selector is a local variable that the POU itself only sets to numbers from the labels (with an initial value from the labels too), or a function block input that every call sets to a number from the labels.

**Example and details:** https://plc-linter.com/rules/case-without-else

**Fix:**
- Add an `ELSE` branch with default handling (signal/log/safe state).
- If all selector values are truly covered, keep `ELSE` with an explanatory comment.

### `empty-branch` · Empty IF/loop branch
**Reads:** An IF/ELSIF/ELSE branch or a loop body is empty (`THEN END_IF`, `DO END_FOR`): the logic was either never written or cut out during an edit and the construct left behind.

**Example and details:** https://plc-linter.com/rules/empty-branch

**Fix:**
- Fill the branch with logic or remove the empty IF/loop.
- If it is empty on purpose, leave an explanatory comment.

### `for-unsigned-minus-one` · Loop up to X - 1 with an unsigned X
**Reads:** The upper bound `X - 1` with an unsigned X (UINT, WORD, UDINT, DWORD and the like) is never negative: with X = 0 the subtraction wraps around and yields the type's maximum, 65535 for a WORD. A loop that should not run at all runs tens of thousands of times per scan: the cycle time blows past the watchdog, and if the counter indexes an array, reads and writes go far beyond its bounds (without CheckBounds that corrupts neighbouring memory). The rule stays silent if X is a constant or the project somewhere checks `X > 0`, `X >= 1`, `X <> 0`, `X = 0` or clamps `X := MAX(…)`/`LIMIT(…)`. Most often X is a unit count entered on the HMI: during commissioning or after replacing the controller, zero is its most likely value.

**Example and details:** https://plc-linter.com/rules/for-unsigned-minus-one

**Fix:**
- Wrap the loop in `IF X > 0 THEN … END_IF` or clamp the value where it is entered: `X := LIMIT(1, X, N_MAX);`.
- If X indexes an array, check the upper end too: `X - 1` must not exceed the array's declared bound.

### `heating-dhw-fault-opens` · DHW: valve opens on a sensor fault
**Reads:** In the sensor-fault branch (or "not AUTO") the program should drive the actuator to a safe position, and which position is safe depends on the circuit. For space heating, fully open is usually right: the building does not freeze. For domestic hot water, an open heating-side valve means maximum heat into the exchanger with no control: overheated water at the tap and a scalding risk. The rule only looks at DHW circuits, and only by explicit markers: DHW/GVS in the POU or output name. In the branch that runs on a sensor fault (`IF NOT alarm … ELSE` or `IF alarm THEN`) it looks for an "open" output set to TRUE, or an analog valve position set to 50 % or more. Without explicit circuit markers it stays silent. Which position is safe is the process engineer's call: the finding is a question, not a verdict.

**Example and details:** https://plc-linter.com/rules/heating-dhw-fault-opens

**Fix:**
- Agree the safe position of the DHW valve on a sensor fault with the process engineer; it is usually closed or a fixed position, not open.
- If opening is deliberate (for instance, there is independent overheat protection), say so in a comment inside the fault branch.

### `implicit-check-disabled` · Check present but not active
**Reads:** A check function exists in the project but is not active: either not registered (no CheckFunction tag, so the runtime never calls it), or an entire category (bounds/division/range/pointers) has no active check.

**Example and details:** https://plc-linter.com/rules/implicit-check-disabled

**Fix:**
- Regenerate the POUs for Implicit Checks via the standard CODESYS dialog: that gives the check its `CheckFunction` registration so the runtime calls it.
- Add the missing category (bounds/division/range/pointer) via `Add Object → POUs for Implicit Checks`.

### `index-mismatch` · Line indexes differently from its group
**Reads:** Across a group of similar lines the relation between index positions holds nearly everywhere but is broken in one line: eleven lines write to their own channel, the twelfth writes to someone else's. That is what a copied neighbouring branch with partial renumbering looks like. The rule does not compare whole lines: numbers from different dimensions (boiler number and alarm block number) coincide routinely, and that case is accounted for. This is a heuristic, so before changing anything check whether the line is a deliberate exception.

**Example and details:** https://plc-linter.com/rules/index-mismatch

**Fix:**
- Compare the line with its neighbours in the group: usually the destination was not renumbered: `w_cascadK4 := r_cascadK4` instead of `w_cascadK3 := r_cascadK4`.
- If the line is a deliberate exception, put a comment next to it. That saves the next reader, and you in six months, an investigation.

### `int-division` · Integer division (lost fraction?)
**Reads:** Dividing an integer by an integer drops the fraction: by an integer constant (`iSum / 10`), and by an integer variable when the result goes into a REAL (`rRatio := iA / iB`: the division runs in integers and the fraction is lost before the conversion, with no compiler warning). Use /N.0 or *_TO_REAL if precision matters.

**Example and details:** https://plc-linter.com/rules/int-division

**Fix:**
- Cast to REAL: `r := INT_TO_REAL(x) / N.0;`
- Or divide by a real constant: `x / 10.0` instead of `x / 10`.

### `missing-implicit-checks` · No POUs for implicit checks (runtime guards)
**Reads:** The project has no implicit check functions (CheckBounds, CheckDivReal, CheckRange…, CheckPointer). They are added manually; without them the runtime does NOT intercept array-bounds overruns, division by zero and the like. Instead of graceful handling you get an exception or memory corruption. Not applied to CODESYS 4 1.x: such functions cannot be added there (the IDE has no command for it, and the compiler ignores a POU with that name).

**Example and details:** https://plc-linter.com/rules/missing-implicit-checks

**Fix:**
- Add the object: in CODESYS right-click Application → `Add Object → POUs for Implicit Checks`, tick the ones you need (Bounds, Division, Range, Pointer).
- Make sure the implementation is not empty: the default stubs protect, an empty body does not.

### `output-never-written` · Nothing ever drives this alarm output
**Reads:** A variable is bound to a module output (a digital or analogue channel marked as output), its name or comment says it is an alarm, and yet no line of code, no screen and no graphical body ever writes it. So the output stays off forever: the burner, the panel or the control room waits for an alarm signal from the PLC that will never come. It mirrors the rule "nothing ever raises this alarm": there an input has no source, here an output has no author. The rule deliberately looks only at outputs with an explicit direction and only at alarm-like ones: ordinary start outputs on panel PLCs are legitimately switched by the screen, and a PLCopenXML export does not show screen bindings. In a .export they are visible and are taken into account.

**Example and details:** https://plc-linter.com/rules/output-never-written

**Fix:**
- Find where the alarm is formed (the common alarm, the latch) and assign it to the output: `gvl.alarm_out := gvl.AllAlarm;`, one line next to the latch itself.
- If the output is no longer needed, remove the channel binding in the device tree: a wired but dead output misleads fitters and commissioning engineers.

### `output-stuck-outside-modes` · Output freezes when no mode branch applies
**Reads:** Unit control is often written as a chain of modes: `IF sensor_ok AND AUTO THEN … ELSIF MANUAL THEN … END_IF`. A discrete output (open/close, start) is switched on and off inside every branch. If there is no fallback branch and nothing outside the chain touches the output, then in any state not covered by a branch (sensor fault, selector at OFF, lost link) the output keeps last scan's value. If an open command was active at that moment, the relay stays energised until the limit switch, and the software position estimate stops updating. The rule leaves set/reset latches alone (a branch that only sets or only clears the output is meant to hold state) as well as chains whose conditions cover every combination.

**Example and details:** https://plc-linter.com/rules/output-stuck-outside-modes

**Fix:**
- Add an ELSE branch that puts the output into a safe state (usually both relays off), or reset the output before the chain.
- Agree with the process engineer what is safe for this unit: for some it is stop, for others fully open; either way the decision belongs in the code, not in the previous scan.

### `param-family-outlier` · Parameter fed from another unit's settings
**Reads:** A call to a unit's control block normally receives that unit's settings as one family: `Cfg.rValvePeriod`, `Cfg.rValveMinMove`, `Cfg.rValveMaxMove`. The rule looks for a call where one argument comes from a neighbouring family (`Cfg.rBurnerFullMove`) even though the value of the call's own family with the same tail exists in the project (`Cfg.rValveFullMove`). That is the trace of copying from a neighbouring unit. It is dangerous because commissioning does not reveal it: by default both settings are often equal and everything works. The defect shows only when one of them is changed, and from then on the position model, delay or protection of this unit runs on someone else's setting. Channel numbers are not compared here: a mixed-up number is what param-channel-mismatch catches.

**Example and details:** https://plc-linter.com/rules/param-family-outlier

**Fix:**
- Pass the value from the call's own family (its name is in the message) and check that its default is right.
- If the units really share one setting, give it a common name not tied to either unit, so the next person copying the code does not take it for a mistake.

### `real-to-time-mul` · REAL_TO_TIME(...)*N truncates the setpoint
**Reads:** REAL_TO_TIME treats the number as milliseconds and truncates the fraction before conversion, so fractional time setpoints are lost. Multiply before REAL_TO_TIME.

**Example and details:** https://plc-linter.com/rules/real-to-time-mul

**Fix:**
- Multiply BEFORE the conversion: `T := REAL_TO_TIME(sec * 1000.0);`
- Or: `T := DINT_TO_TIME(REAL_TO_DINT(sec * 1000.0));`

### `real-to-word-mul` · REAL_TO_WORD(...)*N may overflow WORD
**Reads:** WORD is limited to 0..65535, so make sure the product does not overflow.

**Example and details:** https://plc-linter.com/rules/real-to-word-mul

**Fix:**
- Check the range; if the product can exceed 65535, use DWORD or UDINT.

### `self-assignment` · Assignment of a variable to itself
**Reads:** A line like `x := x;` assigns a variable to itself and does nothing. Usually a typo on the right-hand side (another variable was meant) or a leftover from deleted logic.

**Example and details:** https://plc-linter.com/rules/self-assignment

**Fix:**
- The right-hand side probably should be another variable (a typo); check the intent.
- If the line is redundant, remove it.

### `signal-without-source` · Nothing ever raises this alarm
**Reads:** A boolean state signal (alarm, error, fault) is read in the program's conditions, but no line of code and no module channel ever writes it. It therefore stays at zero forever: the alarm interlock never trips, the lamp on the screen never lights, the log keeps a dead entry. On site this looks like a healthy protection precisely because it never fires. The usual cause: the signal was expected from outside: the wiring was to be delivered by someone else, or the fieldbus polling was never finished, while the condition is already in the code. The rule deliberately looks only at alarm-style names and only at booleans: commands and setpoints are legitimately written from the visualisation, and sensor values come straight from a channel, and a PLCopenXML export shows neither. Anything bound to a channel in the device tree or mentioned in a graphical body is left alone.

**Example and details:** https://plc-linter.com/rules/signal-without-source

**Fix:**
- Check where the signal is supposed to come from: if it is field wiring or fieldbus polling, bind the variable to its channel and the rule goes quiet.
- If there will be no source, drop the condition together with the variable: a dead interlock is more dangerous than a missing one, because people rely on it.

### `timer-zero-pt` · Timer with zero delay (PT := T#0)
**Reads:** PT is set to zero (T#0S), so the timer fires in the same scan, effectively no delay. Usually a forgotten or wrong time setpoint.

**Example and details:** https://plc-linter.com/rules/timer-zero-pt

**Fix:**
- Set a non-zero delay: `tmr(IN := cond, PT := T#5S);`
- If no delay is needed, remove the timer and act on the condition directly.

### `unsigned-vs-zero` · Unsigned compared against zero
**Reads:** An unsigned variable (UINT, UDINT, WORD, BYTE and the like) is compared against zero in a way whose answer is known in advance: `x < 0` is never true, `x >= 0` is never false. The compiler does not complain, the branch compiles and never runs. Usually this is not a style issue but the trace of a wrongly chosen type: the guard against a negative value was written deliberately and the type silently cancelled it, and where a clamp to zero was expected, the value wraps around instead (0 − 1 on a UINT gives 65535). The `x >= 0` form is particularly nasty inside an alarm condition: it always holds, so the alarm either stays on permanently or masks the real one.

**Example and details:** https://plc-linter.com/rules/unsigned-vs-zero

**Fix:**
- If a negative value is possible, switch the type to a signed one (INT, DINT or REAL). The guard will then do what it was meant to do.
- If a negative value is impossible, drop the dead branch: it gives a false sense of protection to whoever reads the code after you.
- Check the arithmetic above it: on an unsigned type `0 - 1` yields the top of the range, which is exactly what a clamp to zero fails to catch.

### `visu-index-mismatch` · Caption number differs from the index
**Reads:** The number in an element's caption does not match the index in the bound variable: the caption says "Boiler 3" while the variable is `alarm_kotel[2]`. It is the same copy-paste trace, except here the error is visible right in the caption-to-binding pair. Format digits are stripped from the caption before comparing: on a live project `%2.0f Гц` next to `act_FH1` produced false positives: 2 and 0 are width and precision, not an equipment number.

**Example and details:** https://plc-linter.com/rules/visu-index-mismatch

**Fix:**
- Fix whichever is wrong: the index in the binding, or the number in the caption. On site the operator trusts the caption.
- If the caption number refers to something other than the array index (a position on the diagram, say), spell that out in the caption so the mismatch does not read as an error.

### `visu-two-labels` · One variable under two captions
**Reads:** The same variable is displayed on a screen next to different captions. This is almost always a copied element: "Pump 1" was drawn, duplicated next to it, the caption was fixed and the binding was not. The operator sees two instruments that in fact show one, and on site this surfaces exactly when a decision is made from the reading. Captions are compared by meaning: output formats (`%d`, `%.1f`) are stripped and extra whitespace is not treated as a difference.

**Example and details:** https://plc-linter.com/rules/visu-two-labels

**Fix:**
- Check the binding against the caption on both elements: the copied one usually kept its neighbour's variable.
- For identical instruments a single visualisation template with a variable parameter is easier: there is nothing to copy and no binding to drift.

### `watchdog-disabled` · Task watchdog disabled
**Reads:** A cyclic task has its watchdog disabled. If the scan overruns or hangs (e.g. a long cycle), the controller won't restart the task automatically. This matters most for the main control task.

**Example and details:** https://plc-linter.com/rules/watchdog-disabled

**Fix:**
- Enable the task watchdog: in the task configuration tick Watchdog and set the time (usually a multiple of the cycle, e.g. 100 ms for a 10 ms cycle).
- At least for the main control task; visualization and cloud tasks can go without one.

### `write-series-outlier` · One write in a series goes to another buffer
**Reads:** A block of uniform writes into an exchange buffer (`Real2word(x, ADR(wData[93]))`, `wData[95] := …`) is usually typed by copying the neighbouring block. The rule looks for writes of the same shape that go into a DIFFERENT buffer, with their indices sitting exactly in a hole of the main buffer's numbering: the main buffer's indices stop just before them and resume just after. That is the trace of lines copied without renaming the buffer. The damage is twofold: those cells of the main buffer are never filled (the receiver sees zeros), and in the other buffer the writes overwrite values that someone else puts there. Neither the compiler nor bounds checking complains: both arrays are declared and the indices are legal.

**Example and details:** https://plc-linter.com/rules/write-series-outlier

**Fix:**
- Compare the buffer name with the neighbouring lines of the series: if it is the same exchange table, change the buffer and the hole in the numbering closes.
- If writing to the other buffer is intended, move it out of the series into its own block with a comment, so nobody takes it for a copy error and "fixes" it back.


## ⚪ Low (10)

### `copy-paste` · Duplicated logic block (copy-paste)
**Reads:** Structurally identical blocks (even with renamed tags) are a source of bugs: a fix in one place is forgotten in the others, and copy-pasting someone else's loop drags along its gating flags. A candidate for a shared parameterised FB.

**Example and details:** https://plc-linter.com/rules/copy-paste

**Fix:**
- Create one FUNCTION_BLOCK with input parameters (setpoints, loop tags) and instantiate it per loop.
- For per-channel repeats, use a FOR loop over an array of structures.

### `dead-pou` · Dead code: a POU nobody calls
**Reads:** The POU is never called and never used as a type: dead code, or a forgotten name change (check against the spec before deleting).

**Example and details:** https://plc-linter.com/rules/dead-pou

**Fix:**
- If it is not needed, delete the POU.
- A forgotten version: check the call name against the spec, possibly a typo in the name.

### `deep-nesting` · Deep IF nesting
**Reads:** Deeply nested IFs are hard to read and easy to get wrong. A sign the block should be simplified (early exits, guards) or part of it extracted into a separate FB/method.

**Example and details:** https://plc-linter.com/rules/deep-nesting

**Fix:**
- Invert the conditions and use early exits (`RETURN`/`CONTINUE`) instead of nesting.
- Extract the inner levels into a separate FUNCTION_BLOCK or method.

### `double-semicolon` · Double `;;` (empty statement)
**Reads:** A stray empty statement `;;` is harmless, but a trace of a sloppy edit.

**Example and details:** https://plc-linter.com/rules/double-semicolon

**Fix:**
- Remove the extra `;`.

### `magic-number` · Magic number: a raw constant in code
**Reads:** A large/fractional raw constant without a name is easy to miss when changing a setpoint and hard to understand. Move it to a VAR CONSTANT. Array indices, FOR bounds and small integers (<16) don't count; equal constants are grouped by value.

**Example and details:** https://plc-linter.com/rules/magic-number

**Fix:**
- Declare a named constant and use it: `VAR CONSTANT SEC_PER_HOUR : UDINT := 3600; END_VAR`

### `missing-comments` · POU without a single comment
**Reads:** A POU with substantial logic and not a single comment is a nightmare when troubleshooting six months later. At least a purpose header and notes on the non-obvious parts.

**Example and details:** https://plc-linter.com/rules/missing-comments

**Fix:**
- Add a POU purpose header and comments on setpoints/guards and non-obvious parts.

### `naming` · Cryptic variable name
**Reads:** Single-character names (other than counters i/j/k/n) are unreadable during maintenance. I/O tags and FB pins are left alone.

**Example and details:** https://plc-linter.com/rules/naming

**Fix:**
- Give it a meaningful name by purpose (e.g. `iRetryCount` instead of `n`).

### `plcopen-naming` · Name off the PLCopen standard
**Reads:** PLCopen standard: a variable name starts with a type prefix (BOOL→x, INT→i, REAL→r, DINT→di, TIME→t, WORD→w …). An optional conformance check.

**Example and details:** https://plc-linter.com/rules/plcopen-naming

**Fix:**
- Rename by the prefix table: `value : REAL` → `rValue`, `cnt : INT` → `iCnt`.
- If you do not need PLCopen naming, simply leave this profile off.

### `routine-size` · Bloated routine (decomposition candidate)
**Reads:** An overly long routine is hard to read and edit. Extract the repeated logic into a FUNCTION_BLOCK: shorter and reusable.

**Example and details:** https://plc-linter.com/rules/routine-size

**Fix:**
- Extract the repeated parts into a parameterised FUNCTION_BLOCK.
- Split by zones (control / protections / metering) into separate FBs or methods.

### `unused-local` · Unused local variable
**Reads:** A local variable is declared in VAR but never appears in the POU body or its actions or methods: a leftover from deleted logic, or a typo in the body (in which case a different variable is doing the work).

**Example and details:** https://plc-linter.com/rules/unused-local

**Fix:**
- Remove the unused declaration.
- Or wire the variable into the logic if it was forgotten.
