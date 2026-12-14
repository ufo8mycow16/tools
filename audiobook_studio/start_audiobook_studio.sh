#!/usr/bin/env bash
# Kept so any old shortcut still works: opens the Audiobook Studio app window.
exec /usr/bin/python3 "$(dirname "$(readlink -f "$0")")/studio_app.py" "$@"
