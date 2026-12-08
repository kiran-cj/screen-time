"""The tracker state machine (spec sections 3 to 7).

Pure logic with no Windows calls. It receives timestamped events (foreground change, lock,
unlock, suspend, resume, idle check, shutdown), keeps the current state and the open span, and
emits finished spans and state-log entries. Idle backdating, midnight splits and the minimum
span length all live here.
"""
