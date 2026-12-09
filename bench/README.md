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

Each new dependency (media session bindings, audio enumeration) gets its own row here, measured
before and after it is added.

| Date | Implementation | Build | Working set | Private memory | CPU time | Notes |
|---|---|---|---|---|---|---|
| 2026-12-09 | Python 3 (venv, `pythonw`) | MVP, no runtime dependencies (`ctypes` only) | 28.6 MB | 11.3 MB | 0.33 s | One day of normal use on a Windows laptop; uptime not recorded, so the CPU figure may cover less than a full day |

A venv `pythonw` shows up as two processes: a small launcher stub (6.2 MB working set, 1.1 MB
private, no CPU) plus the real interpreter. The table counts only the interpreter.

Measured with:

```
Get-Process pythonw | Select-Object WorkingSet64, PrivateMemorySize64, TotalProcessorTime, StartTime
```

Include `StartTime` next time, so CPU time can be divided by uptime.
