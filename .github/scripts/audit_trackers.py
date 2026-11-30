#!/usr/bin/env python3
"""Audit & update nostrability tracker issue tables.

Reads update definitions from a JSON config, fetches each issue body via `gh`,
parses the markdown table, appends new rows if the app isn't already present,
and optionally writes the updated body back.

Usage:
    python3 audit_trackers.py [--dry-run]   # dry-run is default
    python3 audit_trackers.py --apply        # actually write changes

Dependencies: Python 3.10+ stdlib only.  Requires `gh` CLI authenticated.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time

REPO = "nostrability/nostrability"


# ── Table format detection ───────────────────────────────────────────────────

def detect_table_format(body):
    """Find the first markdown table in the body, returning format metadata.

    Returns dict with:
        header_line_idx: index in lines list
        sep_line_idx: index of separator row
        last_row_idx: index of last data row
        has_leading_pipe: whether rows start with |
        has_trailing_pipe: whether rows end with |
        header_cells: list of header text (raw, not stripped of bold)
        col_count: number of columns
    Or None if no table found.
    """
    lines = body.split('\n')

    for i, line in enumerate(lines):
        stripped = line.strip()
        # Detect separator row
        if re.match(r'^[\s|]*:?-{2,}:?[\s|]*(\|[\s]*:?-{2,}:?[\s|]*)+$', stripped):
            if i == 0:
                continue
            header_line = lines[i - 1]
            header_stripped = header_line.strip()

            # Detect pipe style from header
            has_leading_pipe = header_stripped.startswith('|')
            has_trailing_pipe = header_stripped.endswith('|')

            # Parse header cells
            cells = header_stripped.split('|')
            if has_leading_pipe and cells and cells[0].strip() == '':
                cells = cells[1:]
            if has_trailing_pipe and cells and cells[-1].strip() == '':
                cells = cells[:-1]
            cells = [c.strip() for c in cells]

            if len(cells) < 2:
                continue

            # Find last data row
            last_row_idx = i  # default to separator
            j = i + 1
            while j < len(lines):
                row_stripped = lines[j].strip()
                if not row_stripped or '|' not in row_stripped:
                    break
                # Check it's actually a data row (has some content)
                row_cells = row_stripped.split('|')
                if has_leading_pipe and row_cells and row_cells[0].strip() == '':
                    row_cells = row_cells[1:]
                if has_trailing_pipe and row_cells and row_cells[-1].strip() == '':
                    row_cells = row_cells[:-1]
                if any(c.strip() for c in row_cells):
                    last_row_idx = j
                j += 1

            return {
                'header_line_idx': i - 1,
                'sep_line_idx': i,
                'last_row_idx': last_row_idx,
                'has_leading_pipe': has_leading_pipe,
                'has_trailing_pipe': has_trailing_pipe,
                'header_cells': cells,
                'col_count': len(cells),
            }
    return None


def extract_app_names(body, fmt):
    """Extract existing app names from the table (case-insensitive)."""
    lines = body.split('\n')
    names = set()

    for j in range(fmt['sep_line_idx'] + 1, len(lines)):
        row_stripped = lines[j].strip()
        if not row_stripped or '|' not in row_stripped:
            break
        cells = row_stripped.split('|')
        if fmt['has_leading_pipe'] and cells and cells[0].strip() == '':
            cells = cells[1:]
        if fmt['has_trailing_pipe'] and cells and cells[-1].strip() == '':
            cells = cells[:-1]
        if cells:
            raw = cells[0].strip()
            # Strip markdown links: [text](url) -> text
            m = re.match(r'\[([^\]]+)\]\([^)]*\)', raw)
            if m:
                raw = m.group(1).strip()
            # Strip bold: **text** -> text
            raw = re.sub(r'\*\*([^*]+)\*\*', r'\1', raw).strip()
            # Strip platform annotations: "Damus (iOS/macOS)" -> "damus"
            raw = re.sub(r'\s*\(.*?\)\s*$', '', raw).strip()
            if raw:
                names.add(raw.lower())

    return names


def build_row(fmt, cell_values):
    """Build a new table row matching the detected format.

    cell_values: list of strings, one per column (including app name in [0]).
    """
    # Pad or truncate to match column count
    while len(cell_values) < fmt['col_count']:
        cell_values.append('')
    cell_values = cell_values[:fmt['col_count']]

    if fmt['has_leading_pipe'] and fmt['has_trailing_pipe']:
        return '| ' + ' | '.join(cell_values) + ' |'
    elif fmt['has_leading_pipe']:
        return '| ' + ' | '.join(cell_values)
    elif fmt['has_trailing_pipe']:
        return ' | '.join(cell_values) + ' |'
    else:
        return '|'.join(cell_values)


def insert_row(body, fmt, new_row_text):
    """Insert a new row after the last data row of the table."""
    lines = body.split('\n')
    insert_idx = fmt['last_row_idx'] + 1
    lines.insert(insert_idx, new_row_text)
    return '\n'.join(lines)


# ── GitHub API ───────────────────────────────────────────────────────────────

def fetch_issue_body(issue_num):
    """Fetch issue body via gh CLI."""
    cmd = [
        "gh", "issue", "view", str(issue_num),
        "-R", REPO,
        "--json", "body",
        "-q", ".body",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  ERROR: Failed to fetch #{issue_num}: {result.stderr.strip()}")
        return None
    return result.stdout


def update_issue_body(issue_num, new_body):
    """Update issue body via gh CLI using a temp file."""
    with tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False,
                                     encoding='utf-8') as f:
        f.write(new_body)
        tmppath = f.name

    try:
        cmd = [
            "gh", "issue", "edit", str(issue_num),
            "-R", REPO,
            "--body-file", tmppath,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"  ERROR: Failed to update #{issue_num}: {result.stderr.strip()}")
            return False
        return True
    finally:
        os.unlink(tmppath)


# ── Update definitions ───────────────────────────────────────────────────────
# Each entry: issue_number -> list of {app, cells, comment}
# cells maps column header keywords (lowercase) to values.
# The script matches headers case-insensitively.

TIER1_UPDATES = {
    # ── nak ──────────────────────────────────────────────────────────────
    68: [{"app": "nak", "cells": {"deletion": "✅"}, "comment": "`nak event --kind 5` creates kind:5 deletion events"}],
    69: [{"app": "nak", "cells": {"outbox": "✅", "inbox": "✅", "algorithm": "direct relay hint", "1yr recall": "n/a"}, "comment": "`nak req --outbox`, `nak outbox list`"}],
    103: [{"app": "nak", "cells": {"nip-13": "✅", "show pow": "✅", "create": "✅"}, "comment": "`nak event --pow <difficulty>`"}],
    135: [
        {"app": "nak", "cells": {"search": "✅"}, "comment": "`nak req --search <query>`"},
        {"app": "notedeck", "cells": {"search": "✅"}, "comment": "v0.4.0 'Fulltext note search'"},
    ],
    144: [
        {"app": "nak", "cells": {"read": "✅"}, "comment": "`nak decode`/`nak fetch` resolve NIP-05 identifiers"},
        {"app": "notedeck", "cells": {"read": "✅"}, "comment": "NIP-05 verification checkmark"},
        {"app": "jumble", "cells": {"read": "✅"}, "comment": "`nip05.ts`, `useFetchNip05.tsx`, NIP-05 badge UI"},
    ],
    169: [{"app": "nak", "cells": {"nip-17": "✅"}, "comment": "`nak gift wrap`/`nak gift unwrap` (NIP-59 gift wrap for NIP-17 DMs)"}],
    238: [{"app": "nak", "cells": {"functionality": "✅"}, "comment": "`nak admin` — full NIP-86 relay management CLI"}],
    254: [{"app": "nak", "cells": {"read": "✅", "write": "✅"}, "comment": "`nak group forum` creates kind:11 posts; `nak` decodes/displays kind:11"}],
    80: [
        {"app": "nak", "cells": {"read": "✅", "create": "✅"}, "comment": "`nak group forum comment` creates kind:1111"},
        {"app": "jumble", "cells": {"read": "✅", "create": "✅"}, "comment": "kind:1111 with k/K tags in draft-event.ts"},
        {"app": "nostur", "cells": {"read": "✅"}, "comment": "kind:1111 `.comment` in NEventKind"},
    ],

    # ── notedeck ─────────────────────────────────────────────────────────
    257: [
        {"app": "notedeck", "cells": {"see": "✅", "create": "✅"}, "comment": "[v0.4.0 changelog](https://github.com/damus-io/notedeck/releases/tag/v0.4.0)"},
        {"app": "jumble", "cells": {"see": "✅", "create": "✅"}, "comment": "`createReactionDraftEvent` + emoji picker UI"},
    ],
    156: [{"app": "notedeck", "cells": {"see": "✅", "send": "✅"}, "comment": "v0.4.0 'Zaps! NWC/Wallet ui'"}],
    77: [
        {"app": "notedeck", "cells": {"nwc": "✅"}, "comment": "v0.4.0 wallet UI, `nwc` crate dep"},
        {"app": "jumble", "cells": {"nwc": "p"}, "comment": "via @getalby/bitcoin-connect"},
    ],
    237: [
        {"app": "notedeck", "cells": {"nip-27": "✅", "implementation": "✅"}, "comment": "v0.4.0 'User Tagging'"},
        {"app": "jumble", "cells": {"nip-27": "✅", "implementation": "✅"}, "comment": "Embedded event/mention regex, nostr: URI handling"},
    ],
    82: [
        {"app": "notedeck", "cells": {"nip-51": "p"}, "comment": "v0.8.0-rc2 'Follows view and follows list columns'"},
        {"app": "jumble", "cells": {"nip-51": "✅", "kind30003": "✅", "kind30000": "✅"}, "comment": "Bookmarks, mute lists, pin lists (3 providers in codebase)"},
    ],

    # ── jumble ───────────────────────────────────────────────────────────
    68: [{"app": "jumble", "cells": {"deletion": "✅"}, "comment": "`createDeletionRequestDraftEvent` in draft-event.ts"}],
    97: [{"app": "jumble", "cells": {"view": "✅"}, "comment": "`LongFormArticle` component, kind:30023 rendering"}],
    248: [{"app": "jumble", "cells": {"read": "✅", "write": "✅"}, "comment": "Report dialog, kind:1984 events"}],
    133: [{"app": "jumble", "cells": {"adds": "✅"}, "comment": "`getImetaInfoFromImetaTag`, imeta generation in posting flow"}],
    73: [{"app": "jumble", "cells": {"nip-46": "✅", "client": "✅", "bunker:": "✅"}, "comment": "`bunker.signer.ts` using nostr-tools/nip46"}],
    103: [{"app": "jumble", "cells": {"nip-13": "✅", "create": "✅"}, "comment": "`minePow` from nostr-tools/nip13"}],
    69: [{"app": "jumble", "cells": {"outbox": "✅", "inbox": "✅"}, "comment": "`getRelayListFromEvent` kind:10002 relay list handling"}],

    # ── nostur ───────────────────────────────────────────────────────────
    133: [{"app": "nostur", "cells": {"adds": "✅", "blurhash": "✅"}, "comment": "v1.19.0 'Add blur hash metadata when posting images'"}],
    242: [{"app": "nostur", "cells": {"kind 22": "✅"}, "comment": "v1.25.0 'short videos only feed (diVines)' kind:22 support"}],
}

# Issue 68 has two entries (nak and jumble) — merge them
# We need to handle the fact that dict keys must be unique.
# Restructure as list of (issue_num, update_dict) tuples.

TIER1_UPDATES_LIST = [
    # ══════════════════════════════════════════════════════════════════════
    # WAVE 1 (applied 2026-03-18): nak, notedeck, jumble, nostur
    # These are already applied — script will skip (app already in table).
    # ══════════════════════════════════════════════════════════════════════

    # ── nak ──
    (68, {"app": "nak", "cells": {"deletion": "✅"}, "comment": "`nak event --kind 5` creates kind:5 deletion events"}),
    (69, {"app": "nak", "cells": {"outbox": "✅", "inbox": "✅", "algorithm": "direct relay hint", "1yr recall": "n/a"}, "comment": "`nak req --outbox`, `nak outbox list`"}),
    (103, {"app": "nak", "cells": {"nip-13": "✅", "show pow": "✅", "create": "✅"}, "comment": "`nak event --pow <difficulty>`"}),
    (135, {"app": "nak", "cells": {"search": "✅"}, "comment": "`nak req --search <query>`"}),
    (144, {"app": "nak", "cells": {"read": "✅"}, "comment": "`nak decode`/`nak fetch` resolve NIP-05 identifiers"}),
    (169, {"app": "nak", "cells": {"nip-17": "✅"}, "comment": "`nak gift wrap`/`nak gift unwrap` (NIP-59 gift wrap for NIP-17 DMs)"}),
    (238, {"app": "nak", "cells": {"functionality": "✅"}, "comment": "`nak admin` — full NIP-86 relay management CLI"}),
    (254, {"app": "nak", "cells": {"read": "✅", "write": "✅"}, "comment": "`nak` reads/writes kind:11 via `nak group forum`"}),
    (80, {"app": "nak", "cells": {"read": "✅", "create": "✅"}, "comment": "`nak group forum comment` creates kind:1111"}),

    # ── notedeck ──
    (257, {"app": "notedeck", "cells": {"see": "✅", "create": "✅"}, "comment": "[v0.4.0 changelog](https://github.com/damus-io/notedeck/releases/tag/v0.4.0)"}),
    (156, {"app": "notedeck", "cells": {"see": "✅", "send": "✅"}, "comment": "v0.4.0 'Zaps! NWC/Wallet ui'"}),
    (77, {"app": "notedeck", "cells": {"nwc": "✅"}, "comment": "v0.4.0 wallet UI, `nwc` crate dep"}),
    (135, {"app": "notedeck", "cells": {"search": "✅"}, "comment": "v0.4.0 'Fulltext note search'"}),
    (144, {"app": "notedeck", "cells": {"read": "✅"}, "comment": "NIP-05 verification checkmark"}),
    (237, {"app": "notedeck", "cells": {"nip-27": "✅", "implementation": "✅"}, "comment": "v0.4.0 'User Tagging'"}),
    (82, {"app": "notedeck", "cells": {"nip-51": "p"}, "comment": "v0.8.0-rc2 'Follows view and follows list columns'"}),

    # ── jumble ──
    (257, {"app": "jumble", "cells": {"see": "✅", "create": "✅"}, "comment": "`createReactionDraftEvent` + emoji picker UI"}),
    (68, {"app": "jumble", "cells": {"deletion": "✅"}, "comment": "`createDeletionRequestDraftEvent` in draft-event.ts"}),
    (82, {"app": "jumble", "cells": {"nip-51": "✅", "kind30003": "✅", "kind30000": "✅"}, "comment": "Bookmarks, mute lists, pin lists (3 providers)"}),
    (97, {"app": "jumble", "cells": {"view": "✅"}, "comment": "`LongFormArticle` component, kind:30023 rendering"}),
    (135, {"app": "jumble", "cells": {"search": "✅"}, "comment": "`SEARCHABLE_RELAY_URLS`, dedicated SearchPage"}),
    (144, {"app": "jumble", "cells": {"read": "✅"}, "comment": "`nip05.ts`, `useFetchNip05.tsx`, NIP-05 badge UI"}),
    (237, {"app": "jumble", "cells": {"nip-27": "✅", "implementation": "✅"}, "comment": "Embedded event/mention regex, nostr: URI handling"}),
    (248, {"app": "jumble", "cells": {"read": "✅", "write": "✅"}, "comment": "Report dialog, kind:1984 events"}),
    (133, {"app": "jumble", "cells": {"adds": "✅"}, "comment": "`getImetaInfoFromImetaTag`, imeta generation"}),
    (73, {"app": "jumble", "cells": {"nip-46": "✅", "client": "✅", "bunker:": "✅"}, "comment": "`bunker.signer.ts` using nostr-tools/nip46"}),
    (77, {"app": "jumble", "cells": {"nwc": "p"}, "comment": "via @getalby/bitcoin-connect"}),
    (103, {"app": "jumble", "cells": {"nip-13": "✅", "create": "✅"}, "comment": "`minePow` from nostr-tools/nip13"}),
    (80, {"app": "jumble", "cells": {"read": "✅", "create": "✅"}, "comment": "kind:1111 with k/K tags"}),
    (69, {"app": "jumble", "cells": {"outbox": "✅", "inbox": "✅"}, "comment": "`getRelayListFromEvent` kind:10002 relay list handling"}),

    # ── nostur ──
    (144, {"app": "nostur", "cells": {"read": "✅", "edit": "✅"}, "comment": "v1.17.0 'Login with nip05'"}),
    (133, {"app": "nostur", "cells": {"adds": "✅", "blurhash": "✅"}, "comment": "v1.19.0 'Add blur hash metadata when posting images'"}),
    (242, {"app": "nostur", "cells": {"kind 22": "✅"}, "comment": "v1.25.0 'short videos only feed (diVines)'"}),
    (80, {"app": "nostur", "cells": {"read": "✅"}, "comment": "kind:1111 `.comment` in NEventKind"}),

    # ══════════════════════════════════════════════════════════════════════
    # WAVE 2 T1: Damus, Amethyst, Primal, njump
    # ══════════════════════════════════════════════════════════════════════

    # ── Damus ──
    (135, {"app": "[Damus](https://github.com/damus-io/damus)", "cells": {"search": "p"}, "comment": "v1.16 NIP-50 filters in NostrDB; v1.7 fulltext search engine (local)"}),

    # ── Amethyst & Wisp & Samizdat ──
    (100, {"app": "Amethyst", "cells": {"nip-55": "✅"}, "comment": "README `[x] NIP-55`; full client-side signer via `nip55AndroidSigner/`"}),
    (100, {"app": "Wisp", "cells": {"nip-55": "✅"}, "comment": "[barrydeen/dark-wisp-android](https://github.com/barrydeen/dark-wisp-android) `RemoteSigner` in `NostrSigner.kt` via Android ContentResolver & fallback intents"}),
    (100, {"app": "Samizdat", "cells": {"nip-55": "✅"}, "comment": "Android NIP-55 client-side signer support audited/verified"}),
    (135, {"app": "[Amethyst](https://github.com/vitorpamplona/amethyst)", "cells": {"search": "✅"}, "comment": "README `[x] NIP-50`; search relay list (kind 10007), `nip50Search/`"}),
    (106, {"app": "Amethyst", "cells": {"nip-35": "✅", "see": "✅", "write": "❌"}, "comment": "README `[x] NIP-35`; `nip35Torrents/` view+comment, no create"}),
    (236, {"app": "Amethyst", "cells": {"type": "Mobile Client", "status": "Active"}, "comment": "README `[x] NIP-54`; kind 30818 `WikiNoteEvent.kt`, view support"}),
    (2, {"app": "Amethyst", "cells": {"calendar": "✅", "see": "✅", "create": "❌"}, "comment": "README `[o] NIP-52` partial; `nip52Calendar/` date/time slots, RSVP, view only"}),
    (84, {"app": "Amethyst", "cells": {"nip-53": "✅", "nip-52": "✅"}, "comment": "README `[x] NIP-53`; `meetingSpaces/` with rooms, presence, hand raise"}),
    (128, {"app": "Amethyst", "cells": {"nip-70": "p"}, "comment": "README `[o] NIP-70` partial; client-side `-` protected tag support"}),

    # ── Primal ──
    (135, {"app": "Primal", "cells": {"search": "✅"}, "comment": "AdvancedSearch on web, iOS, Android via caching service"}),
    (144, {"app": "Primal", "cells": {"read": "✅", "edit": "✅"}, "comment": "NIP-05 read+edit on all platforms; Premium @primal.net addresses"}),
    (189, {"app": "Primal Web", "cells": {"nip-07": "✅"}, "comment": "`window.nostr` extension login via `nostrAPI.ts`"}),
    (169, {"app": "Primal", "cells": {"nip-04": "✅"}, "comment": "NIP-04 encrypted DMs on web, iOS, Android; no NIP-17"}),
    (130, {"app": "Primal", "cells": {"see": "✅", "create": "❌"}, "comment": "Kind:20 picture note reading on all platforms"}),
    (251, {"app": "Primal", "cells": {"nip-78": "✅"}, "comment": "Kind:30078 for app settings, feed preferences, premium features"}),

    # ── njump ──
    (242, {"app": "njump", "cells": {"kind 21": "✅", "kind 22": "✅"}, "comment": "Read-only gateway; renders kind 21/22 with NIP-92 imeta, video player"}),
    (236, {"app": "njump", "cells": {"type": "Web Gateway", "status": "Active"}, "comment": "Kind 30818 wiki rendering with Djot markup, dedicated `wiki_event.templ`"}),
    (257, {"app": "njump", "cells": {"see": "✅", "create": "❌"}, "comment": "Read-only gateway; renders kind 7 reaction events"}),
    (277, {"app": "njump", "cells": {"feature": "✅"}, "comment": "Kind 1063 dedicated `file_metadata.templ`, `nip94.ParseFileMetadata()`"}),
    (237, {"app": "njump", "cells": {"nip-27": "✅", "implementation": "Full rendering"}, "comment": "Renders all `nostr:` URIs as clickable links with resolved names"}),
    (6, {"app": "njump", "cells": {"nip-31": "✅"}, "comment": "`nip31.GetAlt()` on all unknown kinds; dedicated `other.templ` fallback"}),
    (144, {"app": "njump", "cells": {"read": "✅", "emphasis": "✅"}, "comment": "NIP-05 display+validation on profiles, accepts NIP-05 as URL input"}),
    (82, {"app": "njump", "cells": {"nip-51": "✅", "kind30000": "✅"}, "comment": "Kind 30000 FollowSet + kind 39089 StarterPack with dedicated templates"}),
    (216, {"app": "njump", "cells": {"see": "✅", "share": "✅", "create": "❌"}, "comment": "Kind 39089 dedicated `starter_pack.templ`, shareable URLs"}),
    (133, {"app": "njump", "cells": {"adds": "N/A"}, "comment": "Reads NIP-92 imeta tags for kind 20/21/22 media rendering (read-only)"}),
    (180, {"app": "njump", "cells": {"read": "✅"}, "comment": "Uses NIP-65 relay lists via outbox model; displays author relays on profiles"}),
]

# Tier 2: needs manual in-app verification (generated as review list only)
TIER2_REVIEW = [
    {"issue": 237, "app": "nostur", "status": "?", "evidence": "NRTextParser.swift, Mentions.swift — code exists but not verified in-app", "action": "Open nostur, write a note with nostr:npub mention, verify it renders"},
    {"issue": 247, "app": "nostur", "status": "?", "evidence": "isNSFW property in codebase", "action": "Post with content-warning tag, verify nostur blurs/hides it"},
    {"issue": 135, "app": "nostur", "status": "?", "evidence": "Unknown if NIP-50 relay search or local only", "action": "Try searching in nostur — does it hit NIP-50 relays?"},
    {"issue": 135, "app": "jumble", "status": "verify", "evidence": "SearchPage + SEARCHABLE_RELAY_URLS — added as Tier 1 but verify live", "action": "Open jumble.social, try search, confirm results appear"},
]


def match_column(header_cells, key):
    """Find the column index matching a key (case-insensitive, partial match).

    Returns index or None.
    """
    key_lower = key.lower().strip()
    # Strip bold markers from headers for matching
    cleaned = []
    for h in header_cells:
        clean = re.sub(r'\*\*([^*]+)\*\*', r'\1', h).strip().lower()
        cleaned.append(clean)

    # Exact match first
    for i, h in enumerate(cleaned):
        if h == key_lower:
            return i

    # Partial match (key is substring of header or vice versa)
    for i, h in enumerate(cleaned):
        if key_lower in h or h in key_lower:
            return i

    return None


def build_cell_values(fmt, update):
    """Build the cell values list for a new row.

    Maps update['cells'] dict to the correct column positions,
    and places the app name in column 0 and comment in the last column
    if there's a 'comment' header.
    """
    cells = [''] * fmt['col_count']
    cells[0] = update['app']

    # Map each cell value to the right column
    for key, value in update['cells'].items():
        idx = match_column(fmt['header_cells'], key)
        if idx is not None and idx > 0:
            cells[idx] = value

    # Try to place comment in the comment column
    comment = update.get('comment', '')
    if comment:
        comment_idx = match_column(fmt['header_cells'], 'comment')
        if comment_idx is not None and comment_idx > 0:
            cells[comment_idx] = comment
        # If there's a 'notes' column instead
        elif (notes_idx := match_column(fmt['header_cells'], 'notes')) is not None and notes_idx > 0:
            cells[notes_idx] = comment

    return cells


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    apply_mode = '--apply' in sys.argv
    mode_label = "APPLY" if apply_mode else "DRY-RUN"
    print(f"=== Nostrability Tracker Audit ({mode_label}) ===\n")

    # Group updates by issue number
    by_issue = {}
    for issue_num, update in TIER1_UPDATES_LIST:
        by_issue.setdefault(issue_num, []).append(update)

    # Sort by issue number for consistent ordering
    sorted_issues = sorted(by_issue.keys())

    changes = []
    skipped = []
    errors = []

    for issue_num in sorted_issues:
        updates = by_issue[issue_num]
        print(f"--- Issue #{issue_num} ---")

        body = fetch_issue_body(issue_num)
        if body is None:
            errors.append(f"#{issue_num}: failed to fetch")
            continue

        fmt = detect_table_format(body)
        if fmt is None:
            errors.append(f"#{issue_num}: no table found")
            print(f"  SKIP: no parseable table found")
            continue

        print(f"  Table: {fmt['col_count']} cols, leading_pipe={fmt['has_leading_pipe']}, "
              f"trailing_pipe={fmt['has_trailing_pipe']}")
        print(f"  Headers: {fmt['header_cells']}")

        existing_apps = extract_app_names(body, fmt)
        print(f"  Existing apps: {', '.join(sorted(existing_apps))}")

        modified = False
        current_body = body

        for update in updates:
            app_name = update['app']
            if app_name.lower() in existing_apps:
                skipped.append(f"#{issue_num}: {app_name} already present")
                print(f"  SKIP: {app_name} already in table")
                continue

            # Re-detect format after each insertion (line indices shift)
            fmt = detect_table_format(current_body)
            if fmt is None:
                errors.append(f"#{issue_num}: table disappeared after edit")
                break

            cell_values = build_cell_values(fmt, update)
            new_row = build_row(fmt, cell_values)
            print(f"  + {app_name}: {new_row}")

            current_body = insert_row(current_body, fmt, new_row)
            existing_apps.add(app_name.lower())
            modified = True

        if modified:
            if apply_mode:
                print(f"  Writing updated body...")
                time.sleep(1)  # rate limiting
                if update_issue_body(issue_num, current_body):
                    changes.append(f"#{issue_num}: updated")
                    print(f"  ✅ Updated")
                else:
                    errors.append(f"#{issue_num}: write failed")
            else:
                changes.append(f"#{issue_num}: would update")
                # Show diff context
                old_lines = body.split('\n')
                new_lines = current_body.split('\n')
                added = [l for l in new_lines if l not in old_lines]
                for a in added:
                    print(f"  DIFF +| {a}")

        print()

    # Summary
    print(f"\n{'='*60}")
    print(f"Summary ({mode_label}):")
    print(f"  Changes: {len(changes)}")
    for c in changes:
        print(f"    {c}")
    print(f"  Skipped: {len(skipped)}")
    for s in skipped:
        print(f"    {s}")
    print(f"  Errors: {len(errors)}")
    for e in errors:
        print(f"    {e}")

    # Print Tier 2 review list
    print(f"\n{'='*60}")
    print("TIER 2 — Manual verification needed:")
    print(f"{'Issue':<8} {'App':<12} {'Action'}")
    print(f"{'─'*8} {'─'*12} {'─'*50}")
    for item in TIER2_REVIEW:
        print(f"#{item['issue']:<7} {item['app']:<12} {item['action']}")

    if not apply_mode:
        print(f"\nTo apply changes, run: python3 {sys.argv[0]} --apply")


if __name__ == "__main__":
    main()
