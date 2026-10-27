#!/usr/bin/env bash
# Source this file from host-side Secure Boot helpers. Local signed package
# extracts are a fallback when the host does not have these tools installed.
SECURE_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -d "$SECURE_REPO/qemu-run/tool-root/usr/lib/python3.14/site-packages" ]]; then
  export PYTHONPATH="$SECURE_REPO/qemu-run/tool-root/usr/lib/python3.14/site-packages${PYTHONPATH:+:$PYTHONPATH}"
  export PATH="$SECURE_REPO/qemu-run/tool-root/usr/bin:$PATH"
fi
