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
import json, subprocess, sys, time

with open('$CHANGELOG_FILE') as f:
    entries = json.load(f)

for i, entry in enumerate(entries[:5]):  # max 5 per build to avoid spam
    if i > 0:
        print('  Waiting 5 minutes before next post...')
        time.sleep(300)
    title = entry['title']
    detail = entry['detail']
    issue = entry['issue']
    entry_langs = entry.get('langs', [])
    url = f'https://github.com/nostrability/nostrability/issues/{issue}'

    lang_hashtags = ' '.join(f'#{lang}' for lang in entry_langs)
    hashtags = '#nostrability #interop'
    if lang_hashtags:
        hashtags += ' ' + lang_hashtags

    content = f'{title}\n\n{detail}\n\n{url}\n\n{hashtags}'

    cmd = [
        'nak', 'event', '-k', '1',
        '--sec', '${NOSTRABILITY_NSEC}',
        '-c', content,
        '-t', 't=nostrability',
        '-t', 't=interop',
        '-t', f'r={url}',
    ]
    for lang in entry_langs:
        cmd += ['-t', f't={lang}']
    cmd += '$RELAYS'.split()

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0:
        print(f'  Published: {title[:60]}')
    else:
        print(f'  Failed: {title[:60]}: {result.stderr[:100]}', file=sys.stderr)
"

echo "Done publishing to Nostr"
