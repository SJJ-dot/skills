# Debugging Methodology

Evidence-driven workflow for embedded firmware bugs. No project-specific facts here.

## 1. Reproduce and Observe

- Confirm the exact symptom and the conditions that trigger it.
- Capture which code path actually runs — do not assume.
- If the bug is hard to reproduce, go to step 2 before changing logic.

## 2. Add Step Logs First

- Add logs at: branch entries, state changes, each side of critical `if/else`, and before/after callbacks.
- Log the input parameters and current state variables, not just a marker.
- Use a uniform prefix (e.g. `▶TAG`) so the log can be filtered.
- Ask the user to run once and report the logs. Locate the root cause from the logs, not from guesses.

## 3. Isolate the Cause

- Change one thing at a time.
- Distinguish environment/tool issues from logic issues:
  - tool: path with spaces, stale process, port held by another app, wrong symbol address
  - persistence: stale Flash config, missing version bump
  - logic: wrong branch, wrong threshold, timing/window mismatch
- When text logs are unavailable, use SWD RAM reads to expose variables (see SKILL.md section 5).

## 4. Closed-Loop Verification

For every change:
1. Build → confirm `0 Error(s)`.
2. Flash → confirm `Verified OK`.
3. Run → capture runtime evidence (serial frame, RAM value, observed behavior).
4. Compare against expected behavior before declaring done.

## 5. Common Pitfalls

- Assuming new default values took effect when old Flash values persist — bump the config version.
- Reading SWD variables at addresses from a previous build — re-resolve from `.map`.
- Judging stall/detection logic by average values when the signal is intermittent — inspect peak values and timing windows.
- Leaving debug-only hooks that alter product behavior — verify hooks are inert during normal operation.
- Reporting success without an actual runtime check — always state which checks passed or were skipped.
