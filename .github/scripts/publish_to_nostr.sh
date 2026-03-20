#!/usr/bin/env bash
# Publish new changelog entries to Nostr as kind:1 notes using nak.
# Called from CI after dashboard build. Requires NOSTRABILITY_NSEC env var.
set -euo pipefail

RELAYS="wss://relay.damus.io wss://nos.lol wss://relay.ditto.pub"
CHANGELOG_FILE="_site/changelog.json"

if [ -z "${NOSTRABILITY_NSEC:-}" ]; then
  echo "NOSTRABILITY_NSEC not set, skipping Nostr publish"
  exit 0
fi

if [ ! -f "$CHANGELOG_FILE" ]; then
  echo "No changelog file found, skipping Nostr publish"
  exit 0
fi

ENTRY_COUNT=$(python3 -c "import json; print(len(json.load(open('$CHANGELOG_FILE'))))")
if [ "$ENTRY_COUNT" -eq 0 ]; then
  echo "No changelog entries, skipping Nostr publish"
  exit 0
fi

echo "Publishing $ENTRY_COUNT changelog entries to Nostr..."

# Publish each entry as a kind:1 note
python3 -c "
import json, subprocess, sys

with open('$CHANGELOG_FILE') as f:
    entries = json.load(f)

for entry in entries[:5]:  # max 5 per build to avoid spam
    title = entry['title']
    detail = entry['detail']
    issue = entry['issue']
    url = f'https://github.com/nostrability/nostrability/issues/{issue}'

    content = f'{title}\n\n{detail}\n\n{url}\n\n#nostrability #nostr #interoperability'

    cmd = [
        'nak', 'event', '-k', '1',
        '--sec', '${NOSTRABILITY_NSEC}',
        '-c', content,
        '-t', 't=nostrability',
        '-t', 't=nostr',
        '-t', 't=interoperability',
        '-t', f'r={url}',
    ] + '$RELAYS'.split()

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0:
        print(f'  Published: {title[:60]}')
    else:
        print(f'  Failed: {title[:60]}: {result.stderr[:100]}', file=sys.stderr)
"

echo "Done publishing to Nostr"
