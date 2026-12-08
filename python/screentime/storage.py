"""SQLite storage (spec sections 7, 8 and 11).

Applies ``schema.sql`` and the default categories, buffers finished spans and state-log entries
in memory and commits them in one transaction every commit interval (and on lock, suspend and
exit). Keeps ``last_seen`` and the open span in ``meta`` so a crash can be recovered on startup.
"""
