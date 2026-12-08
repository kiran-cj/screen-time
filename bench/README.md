# Benchmarks

How the tracker's own resource use is measured, and the results for each implementation.

## What is measured

- **Memory:** private working set after one hour and after a full day (Task Manager or
  `Get-Process screentime | Select-Object WorkingSet64, PrivateMemorySize64`).
- **CPU time:** total processor time used over a full day of normal use.
- **Wake-ups:** `powercfg /energy` (run as admin, 60 s). The tracker must not appear under
  "Platform Timer Resolution: Outstanding Timer Request".
- **Disk writes:** number of commits per hour.

## Results

No measurements yet. Each new dependency (tray library, media session bindings, audio
enumeration) gets its own row here, measured before and after it is added.
