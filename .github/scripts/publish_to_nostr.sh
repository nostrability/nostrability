#!/usr/bin/env bash
# Publish new changelog entries to Nostr as kind:1 notes using nak.
# Called from CI after dashboard build. Requires NOSTRABILITY_NSEC env var.
set -euo pipefail

RELAYS="wss://relay.damus.io wss://nos.lol wss://relay.ditto.pub"
CHANGELOG_FILE="_site/changelog.json"
STATE_FILE=".github/scripts/prev_state.json"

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

# Persist state before posting so that if the job times out mid-posting,
# the already-diffed state is saved and the next run won't re-diff the same
# trackers. Unposted entries from this run are lost but were real changes —
# the next run will only catch genuinely new changes.
git config user.name "github-actions[bot]"
git config user.email "github-actions[bot]@users.noreply.github.com"
if ! git diff --quiet "$STATE_FILE" 2>/dev/null; then
  git add "$STATE_FILE"
  git commit -m "chore: update dashboard state for changelog diffing [skip ci]"
  for i in 1 2 3; do
    if git push; then
      echo "State persisted before publishing"
      break
    fi
    echo "Push failed (attempt $i/3), rebasing and retrying..."
    sleep $((i * 2))
    git pull --rebase origin "${GITHUB_REF_NAME:-main}"
  done
fi

# Publish each entry as a kind:1 note, 5 minutes apart
python3 -c "
import json, subprocess, sys, time

with open('$CHANGELOG_FILE') as f:
    entries = json.load(f)

for i, entry in enumerate(entries):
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
        print(f'  Published ({i+1}/{len(entries)}): {title[:60]}')
    else:
        print(f'  Failed ({i+1}/{len(entries)}): {title[:60]}: {result.stderr[:100]}', file=sys.stderr)
"

echo "Done publishing to Nostr"
