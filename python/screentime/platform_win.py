"""The Windows layer (spec section 13). The only module that talks to Win32.

Creates one hidden message-only window and runs its message loop, which costs no CPU while
waiting. It registers the foreground event hook, session lock notifications and power
notifications, runs the idle-check timer and translates each message into a tracker event.
"""
