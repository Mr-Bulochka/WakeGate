import sys

from wakegate.__main__ import main

try:
    main()
except SystemExit as exc:
    # Started by double click: keep the window open so the error can be read.
    # The scheduled task passes arguments and must exit to be restarted.
    if exc.code and len(sys.argv) == 1 and sys.stdin and sys.stdin.isatty():
        print(exc.code, file=sys.stderr)
        input("Enter: exit")
        sys.exit(1)
    raise
