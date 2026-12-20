#!/usr/bin/env python3
"""Read a grub.cfg on stdin; print 'SUBMENU_ID>ENTRY_ID' for the first non-recovery menuentry inside the
'Advanced options' submenu whose title ends with the given kernel pattern (e.g. rt-amd64). Exit 1 if none."""
import re, sys
pat = sys.argv[1]
sub = None
for line in sys.stdin:
    m = re.match(r"\s*submenu '[^']*' \$menuentry_id_option '([^']+)'", line)
    if m:
        sub = m.group(1)
    m = re.match(r"\s*menuentry '([^']*)'.*\$menuentry_id_option '([^']+)'", line)
    if m and sub and m.group(1).endswith(pat) and 'recovery' not in m.group(1):
        print(f'{sub}>{m.group(2)}'); sys.exit(0)
sys.exit(1)
