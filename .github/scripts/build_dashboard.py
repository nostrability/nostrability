#!/usr/bin/env python3
"""Build the Nostrability interoperability dashboard.

Fetches all open issues from nostrability/nostrability via the `gh` CLI,
parses tracker tables, categorizes non-tracker issues, and generates a
self-contained HTML dashboard at _site/index.html.

Dependencies: Python 3.10+ stdlib only. Requires `gh` CLI authenticated.
"""

import base64
import binascii
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

REPO = "nostrability/nostrability"
ISSUE_URL_BASE = f"https://github.com/{REPO}/issues/"

# ── Fetching ──────────────────────────────────────────────────────────────────

def fetch_issues():
    """Fetch all open issues via gh CLI."""
    cmd = [
        "gh", "issue", "list",
        "-R", REPO,
        "--state", "open",
        "--limit", "500",
        "--json", "number,title,labels,body,createdAt,updatedAt",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"ERROR: gh issue list failed: {result.stderr}", file=sys.stderr)
        sys.exit(1)
    issues = json.loads(result.stdout)
    print(f"Fetched {len(issues)} open issues")
    return issues


# ── Table Parsing ─────────────────────────────────────────────────────────────

def parse_status(cell):
    """Normalize a table cell to a status code: y, n, ?, p, or empty."""
    cell = cell.strip()
    if not cell:
        return ""
    # Normalize GitHub emoji shortcodes to Unicode before matching
    cell = cell.replace(":white_check_mark:", "✅").replace(":heavy_check_mark:", "✅")
    cell = cell.replace(":x:", "❌").replace(":negative_squared_cross_mark:", "❌")
    if "✅" in cell:
        if "partial" in cell.lower() or "(" in cell:
            return "p"
        return "y"
    if "❌" in cell:
        return "n"
    if cell == "?":
        return "?"
    low = cell.lower()
    if low in ("yes", "y"):
        return "y"
    if low in ("no", "n"):
        return "n"
    if low in ("partial", "in progress", "wip"):
        return "p"
    # If it's descriptive text (a comment), treat as partial/noted
    if len(cell) > 2:
        return "p"
    return ""


def strip_md_link(text):
    """Extract display text from markdown link: [Text](url) -> Text."""
    # Strip bold first so **[Link](url)** is handled
    text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text.strip())
    m = re.match(r'\[([^\]]+)\]\([^)]*\)', text.strip())
    if m:
        text = m.group(1).strip()
    return text.strip()


def extract_md_url(text):
    """Extract URL from markdown link: [Text](url) -> url, or None."""
    m = re.match(r'\[([^\]]+)\]\(([^)]+)\)', text.strip())
    return m.group(2).strip() if m else None


KNOWN_RELAYS = {
    "strfry", "khatru", "nostr-rs-relay", "nostream", "chorus", "netstr",
    "nosrelay", "immortal", "snowflare", "glienicke", "nostr-relay-server",
    "grain", "noteguard", "citrine", "nostr-relay-nestjs", "relay29",
    "wot-relay", "haven", "satellite.earth", "conductor", "mattn-nostr-relay",
    "nostr-rs-relay", "relay.nostr.watch", "relaypag.es", "monitorlizard.nostr1.com",
}

KNOWN_SDKS = {
    "ndk", "ndk (sdk)", "rust-nostr", "go-nostr", "nostr-tools", "applesauce",
    "applesauce sdk", "welshman", "nak", "nostril", "nostrdb", "snstr",
    "purplebase", "rx-nostr", "nostrify", "nostr-ruby", "mdk", "noscrypt",
    "vector sdk", "nostr-dart", "marmot-ts", "whitenoise-rs", "quartz",
    "nostrphp", "dart ndk", "ndk-wallet", "ndk-mobile",
    "nostr mcp server", "bugstr", "rely", "nonboard",
    "nostr signer capacitor plugin", "aedile",
}

# NIPs with the `relay` tag (PR #2173) — these require/suggest relay implementation
RELAY_TAGGED_NIPS = {1, 4, 9, 11, 13, 17, 29, 40, 42, 43, 45, 50, 59, 62, 66, 70, 77}

ENTITY_COL_NAMES = {
    "app", "application", "relay", "relay/app", "client", "app / library",
    "app/tool", "implementation", "tool", "application/service", "signers",
    "web apps", "library/sdk",
}

# Static fallback: app name (lowercase) -> GitHub owner/repo
GITHUB_REPO_FALLBACK = {
    "damus": "damus-io/damus",
    "amethyst": "vitorpamplona/amethyst",
    "gossip": "mikedilger/gossip",
    "notedeck": "damus-io/notedeck",
    "ditto": "soapbox-pub/ditto",
    "nostrudel": "hzrd149/nostrudel",
    "coracle": "coracle-social/coracle",
    "lume": "lumehq/lume",
    "zapstore": "zapstore/zapstore",
    "snort": "v0l/snort",
    "njump": "fiatjaf/njump",
    "amber": "greenart7c3/Amber",
    "primal ios": "PrimalHQ/primal-ios-app",
    "primal android": "PrimalHQ/primal-android-app",
    "primal web": "PrimalHQ/primal-web-app",
    "primal": "PrimalHQ/primal-web-app",
    "shopstr": "shopstr-eng/shopstr",
    "nos": "planetary-social/nos",
    "nostur": "nostur-com/nostur-ios-public",
    "ndk": "nostr-dev-kit/ndk",
    "nostr-tools": "nbd-wtf/nostr-tools",
    "iris": "irislib/iris-messenger",
    "highlighter": "pablof7z/highlighter",
    "habla.news": "verbiricha/habla.news",
    "habla": "verbiricha/habla.news",
    "yakihonne": "YakiHonne/yakihonne-mobile-app",
    "citrine": "greenart7c3/Citrine",
    "minibits": "minibits-cash/minibits_wallet",
    "enuts": "cashubtc/eNuts",
    "cashu.me": "cashubtc/cashu.me",
    "kashir": "KashirApp/Kashir",
    "nutstash": "cashubtc/nutstash",
    "harbor": "HarborWallet/harbor",
    "macadamia": "zeugmaster/macadamia",
    "ngit-cli": "DanConwayDev/ngit-cli",
    "ngit": "DanConwayDev/ngit-cli",
    "zeus": "ZeusLN/zeus",
    "gittr": "arbadacarbaYK/gittr",
    "blitzwallet": "BlitzWallet/BlitzWallet",
    "blitz": "BlitzWallet/BlitzWallet",
}

# App name (lowercase) -> list of platform tags
APP_PLATFORMS = {
    "damus": ["ios", "desktop"],
    "amethyst": ["android"],
    "primal ios": ["ios"],
    "primal android": ["android"],
    "primal web": ["web"],
    "primal": ["web", "ios", "android"],
    "coracle": ["web"],
    "nostrudel": ["web"],
    "gossip": ["desktop"],
    "snort": ["web"],
    "iris": ["web"],
    "nostur": ["ios", "desktop"],
    "yakihonne": ["web", "ios", "android"],
    "habla.news": ["web"],
    "habla": ["web"],
    "zap.stream": ["web"],
    "zapstream": ["web"],
    "highlighter": ["web"],
    "notedeck": ["desktop", "android"],
    "jumble": ["web"],
    "shopstr": ["web"],
    "lume": ["desktop"],
    "flotilla": ["web"],
    "flotilla-budabit": ["web"],
    "fountain": ["ios", "android"],
    "njump": ["web"],
    "nostria": ["web"],
    "0xchat": ["ios", "android"],
    "chachi": ["web"],
    "minibits": ["android"],
    "enuts": ["ios", "android"],
    "cashu.me": ["web"],
    "kashir": ["android"],
    "nutstash": ["web"],
    "harbor": ["desktop"],
    "macadamia": ["ios"],
    "phoenix": ["ios", "android"],
    "breez": ["ios", "android"],
    "strike": ["ios", "android", "web"],
    "zeus": ["ios", "android"],
    "blitzwallet": ["ios", "android"],
    "blitz": ["ios", "android"],
    "fedi": ["ios", "android"],
    "voyage": ["android"],
    "white noise": ["ios", "android"],
    "amber": ["android"],
    "nos": ["ios"],
    "bitchat": ["web"],
    "zapstore": ["android"],
    "nos2x": ["web"],
    "alby": ["web"],
    "nsec.app": ["web"],
    "ditto": ["server"],
    "strfry": ["server"],
    "khatru": ["server"],
    "nostr-rs-relay": ["server"],
    "nostream": ["server"],
    "chorus": ["server"],
    "relay29": ["server"],
    "wot-relay": ["server"],
    "haven": ["server"],
    "citrine": ["android"],
    "ndk": ["library"],
    "nostr-tools": ["library"],
    "rust-nostr": ["library"],
}

# App name (lowercase) -> primary category
APP_CATEGORIES = {
    # Social — kind-1 microblogging / feed clients
    "damus": "Social", "amethyst": "Social", "primal": "Social",
    "primal ios": "Social", "primal android": "Social", "primal web": "Social",
    "coracle": "Social", "nostrudel": "Social", "gossip": "Social",
    "snort": "Social", "iris": "Social", "nostur": "Social",
    "notedeck": "Social", "lume": "Social", "nostrmo": "Social",
    "jumble": "Social", "nostria": "Social", "nos": "Social",
    "voyage": "Social", "highlighter": "Social", "grimoire": "Social",
    "following-space": "Social", "nosotros": "Social", "stacker-news": "Social",
    "openvibe": "Social", "lumilumi": "Social", "coolr": "Social",
    "yana": "Social", "ccns": "Social", "divine": "Social",
    # Publishing — long-form content creation (kind 30023)
    "habla.news": "Publishing", "habla": "Publishing",
    "yakihonne": "Publishing", "pareto": "Publishing",
    "longform": "Publishing", "untype.app": "Publishing",
    "comet.md": "Publishing", "texstr": "Publishing",
    "notestack": "Publishing", "zap.cooking": "Publishing",
    "decentnewsroom": "Publishing", "blogstack": "Publishing",
    # Portal — read-only web renderers / gateways
    "njump": "Portal", "notecrumbs": "Portal",
    "nocomment": "Portal", "mostr": "Portal",
    # Websites — static site hosting on nostr
    "nsite": "Websites", "nsyte": "Websites", "npub.pro": "Websites",
    "npub-pro": "Websites", "nsite-gateway": "Websites",
    "nsite-cli": "Websites", "nsite-manager": "Websites",
    # Wiki
    "wikifreedia": "Wiki", "alexandria": "Wiki",
    # Messaging — DMs, group chat (NIP-17, NIP-29)
    "0xchat": "Messaging", "chachi": "Messaging",
    "flotilla": "Messaging", "flotilla-budabit": "Messaging",
    "bitchat": "Messaging", "white noise": "Messaging",
    "keychat": "Messaging", "wisp": "Social",
    "groups-app": "Messaging", "samiz": "Messaging",
    # Media — photos, video, music
    "olas": "Media", "fountain": "Media",
    "animestr": "Media", "photostr": "Media", "pinstr": "Media",
    "stemstr": "Media", "slidestr": "Media",
    # Streaming — live video/audio (NIP-53)
    "zap.stream": "Streaming", "zapstream": "Streaming",
    "cornychat": "Streaming", "corny.chat": "Streaming",
    "hivetalk": "Streaming", "nests": "Streaming", "shosho": "Streaming",
    # Signer — key management (NIP-07/46/55)
    "amber": "Signer", "nsec.app": "Signer", "nos2x": "Signer",
    "gooti": "Signer", "nostash": "Signer", "nostria signer": "Signer",
    "nowser": "Signer", "blockcore wallet": "Signer",
    "alby": "Signer", "alby-extension": "Signer",
    # Wallet — Lightning / ecash wallets
    "alby-go": "Wallet", "alby-hub": "Wallet",
    "zeus": "Wallet", "coinos": "Wallet",
    "boardwalkcash": "Wallet", "nutsack": "Wallet",
    "mutiny": "Wallet", "electrum": "Wallet",
    "wallet-of-satoshi": "Wallet", "nutscash": "Wallet",
    "minibits": "Wallet", "enuts": "Wallet", "cashu.me": "Wallet",
    "kashir": "Wallet", "nutstash": "Wallet", "harbor": "Wallet",
    "phoenix": "Wallet", "breez": "Wallet", "strike": "Wallet",
    "lifpay": "Wallet", "lnw.cash": "Wallet", "nuts.cash": "Wallet",
    "sovereign.app": "Wallet", "blitz": "Wallet", "blitzwallet": "Wallet",
    "fedi": "Wallet", "macadamia": "Wallet",
    # Commerce — marketplaces, P2P trading
    "shopstr": "Commerce", "mostro": "Commerce",
    "robosats": "Commerce", "hodlhodl": "Commerce",
    "peach": "Commerce", "plebeian market": "Commerce",
    "satshoot": "Commerce",
    # Dev Tools — git tools (NIP-34), CLI, DVMs
    "gitworkshop": "Dev Tools", "gitcitadel": "Dev Tools",
    "ngit": "Dev Tools", "ngit-cli": "Dev Tools",
    "gittr": "Dev Tools", "gitplaza": "Dev Tools",
    "nak": "Dev Tools", "notebin": "Dev Tools",
    "nostrdvm": "Dev Tools", "routstr": "Dev Tools",
    "nostr-git-ui": "Dev Tools", "viewsource.win": "Dev Tools",
    # App Store
    "zapstore": "App Store",
    # Search
    "ants": "Search", "ants.sh": "Search",
    "nos.today": "Search", "nos-today": "Search",
    "noogle": "Search", "advanced-nostr-search": "Search",
    # Calendar — NIP-52
    "flockstr": "Calendar", "comingle": "Calendar",
    # Blossom — media servers (NIP-B7)
    "route96": "Blossom",
    # Torrents — NIP-35
    "dtan": "Torrents",
}


def parse_github_repo(url):
    """Extract owner/repo from a GitHub URL, or None."""
    m = re.match(r'https?://github\.com/([^/]+)/([^/#?]+)', url)
    if m:
        repo = m.group(2).removesuffix('.git')
        return f"{m.group(1)}/{repo}"
    return None


def collect_app_urls(trackers):
    """Build app_name -> best repo URL mapping from tracker data + fallbacks."""
    url_candidates = {}  # normalized_name -> list of URLs

    for tracker in trackers:
        for row in tracker.get("r", []):
            name = row["a"].lower().strip()
            url = row.get("u")
            if url:
                if name not in url_candidates:
                    url_candidates[name] = []
                if url not in url_candidates[name]:
                    url_candidates[name].append(url)

    # Pick best URL per app: prefer GitHub URLs
    app_urls = {}
    for name, urls in url_candidates.items():
        github_urls = [u for u in urls if 'github.com' in u]
        if github_urls:
            app_urls[name] = github_urls[0]
        elif urls:
            app_urls[name] = urls[0]

    # Apply static fallbacks for missing apps
    for name, repo in GITHUB_REPO_FALLBACK.items():
        if name not in app_urls:
            app_urls[name] = f"https://github.com/{repo}"

    return app_urls


def fetch_github_metadata(app_urls):
    """Fetch star counts and languages for apps with GitHub repos.

    Returns (stars, languages) where:
      stars = {app_name: count}
      languages = {app_name: "Language"}
    """
    # Collect unique repos
    repo_to_apps = {}
    for name, url in app_urls.items():
        repo = parse_github_repo(url)
        if repo:
            if repo not in repo_to_apps:
                repo_to_apps[repo] = []
            repo_to_apps[repo].append(name)

    if not repo_to_apps:
        return {}, {}

    print(f"Fetching metadata for {len(repo_to_apps)} GitHub repos...")
    stars = {}
    languages = {}

    def fetch_one(repo):
        try:
            r = subprocess.run(
                ["gh", "api", f"repos/{repo}", "--jq", "[.stargazers_count, .language]"],
                capture_output=True, text=True, timeout=10
            )
            if r.returncode == 0:
                data = json.loads(r.stdout.strip())
                if isinstance(data, list) and len(data) >= 2:
                    return repo, data[0], data[1]
                print(f"  WARNING: Unexpected metadata payload for {repo}: {r.stdout.strip()!r}", file=sys.stderr)
            else:
                print(f"  WARNING: gh api failed for {repo}: {r.stderr.strip()}", file=sys.stderr)
        except (json.JSONDecodeError, subprocess.TimeoutExpired) as e:
            print(f"  WARNING: Failed to fetch metadata for {repo}: {e}", file=sys.stderr)
        return repo, None, None

    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(fetch_one, repo) for repo in repo_to_apps]
        for f in as_completed(futures):
            repo, count, lang = f.result()
            for app_name in repo_to_apps.get(repo, []):
                if count is not None:
                    stars[app_name] = count
                if lang:
                    languages[app_name] = lang

    print(f"Got metadata for {len(stars)} apps ({len(languages)} with language)")
    return stars, languages


def fetch_schemata_stats():
    """Fetch schema and validator counts from nostrability/schemata."""
    kind_schemas = 0
    validator_langs = 0
    schemata_nips = set()
    try:
        # Fetch kind-* directory paths from source tree
        r = subprocess.run(
            ["gh", "api", "repos/nostrability/schemata/git/trees/master?recursive=true",
             "--jq", '[.tree[] | select(.type == "tree") | .path | select(test("^(nips|mips)/.*/kind-[^/]+$"))]'],
            capture_output=True, text=True, timeout=15
        )
        if r.returncode == 0:
            paths = json.loads(r.stdout.strip())
            kind_schemas = len(paths)
            for p in paths:
                parts = p.split("/")
                if len(parts) >= 2:
                    schemata_nips.add("/".join(parts[:2]))  # e.g. "nips/nip-52", "mips/mip-00"
        # Count validator languages from VALIDATORS.md header row
        r2 = subprocess.run(
            ["gh", "api", "repos/nostrability/schemata/contents/VALIDATORS.md",
             "--jq", ".content"],
            capture_output=True, text=True, timeout=15
        )
        if r2.returncode == 0:
            content = base64.b64decode(r2.stdout.strip()).decode("utf-8")
            # First table header: | Function | JS (ref) | Rust | ... |
            for line in content.splitlines():
                if line.strip().startswith("| Function"):
                    cols = [c.strip() for c in line.split("|") if c.strip()]
                    validator_langs = len(cols) - 1  # subtract "Function" column
                    break
    except (subprocess.TimeoutExpired, ValueError, binascii.Error) as e:
        print(f"  WARNING: Failed to fetch schemata stats: {e}", file=sys.stderr)
    print(f"Schemata: {kind_schemas} kind schemas, {validator_langs} validator languages, {len(schemata_nips)} NIPs")
    return kind_schemas, validator_langs, schemata_nips


def fetch_sherlock_stats():
    """Fetch schema failure rate from nostrability/sherlock summary.json (~100B).

    Falls back to the full findings.json (7MB) if summary.json is not yet available.
    """
    schema_fail_pct = 0.0
    import urllib.request

    for path in ("data/summary.json", "data/findings.json"):
        try:
            r = subprocess.run(
                ["gh", "api", f"repos/nostrability/sherlock/contents/{path}",
                 "--jq", ".download_url"],
                capture_output=True, text=True, timeout=10
            )
            if r.returncode != 0 or not r.stdout.strip():
                print(
                    f"  WARNING: gh api lookup for {path} failed"
                    f" (rc={r.returncode}, stderr={r.stderr.strip()!r},"
                    f" stdout={r.stdout.strip()!r})",
                    file=sys.stderr,
                )
                continue
            url = r.stdout.strip()
            req = urllib.request.Request(url, headers={"User-Agent": "nostrability-dashboard"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read())

            if "schema_fail_pct" in data:
                # summary.json format (new)
                try:
                    schema_fail_pct = float(data.get("schema_fail_pct", 0))
                except (ValueError, TypeError) as e:
                    print(f"  WARNING: malformed summary.json values: {e}", file=sys.stderr)
                    continue
            elif "scan_coverage" in data:
                # findings.json format
                sc = data.get("scan_coverage", {})
                total_valid = int(sc.get("total_valid", 0))
                total_invalid = int(sc.get("total_invalid", 0))
                validated = total_valid + total_invalid
                schema_fail_pct = round(total_invalid / validated * 100, 1) if validated > 0 else 0.0
            elif "total_valid" in data and "total_invalid" in data:
                # summary.json format (old — top-level counts)
                total_valid = int(data.get("total_valid", 0))
                total_invalid = int(data.get("total_invalid", 0))
                validated = total_valid + total_invalid
                schema_fail_pct = round(total_invalid / validated * 100, 1) if validated > 0 else 0.0
            else:
                print(f"  WARNING: {path} has unrecognized format, skipping", file=sys.stderr)
                continue
            break
        except Exception as e:
            print(f"  WARNING: Failed to fetch {path}: {e}", file=sys.stderr)
    print(f"Sherlock: {schema_fail_pct}% schema failure rate")
    return schema_fail_pct


def _normalize_col_header(raw):
    """Strip markdown bold/links from a header cell for matching."""
    h = re.sub(r'\*\*([^*]+)\*\*', r'\1', raw).strip()
    m = re.match(r'\[([^\]]+)\]', h)
    if m:
        h = m.group(1)
    return h.strip()


def _detect_section_type(lines, table_line_idx, first_col_header):
    """Determine entity type from first-col header and nearby ## heading.

    Returns "r" for relay, "c" for client, or None if ambiguous.
    """
    # First-col header is the strongest signal
    fc = first_col_header.lower().strip()
    if fc == "relay":
        return "r"
    if fc in ("library/sdk",):
        return "s"
    if fc in ("client", "app", "application", "signers", "web apps",
              "app/tool"):
        return "c"

    # For ambiguous first-col (empty, "relay/app", "implementation", "tool"),
    # scan backward for a ## heading
    start = max(0, table_line_idx - 10)
    for back in range(table_line_idx - 1, start - 1, -1):
        stripped = lines[back].strip()
        if stripped.startswith('#'):
            low = stripped.lower()
            # Only classify as relay when heading clearly means relay entities
            # (not "relay hint" or "relay URL" etc.)
            if re.search(r'\brelay\s*(implementation|software|support)\b', low):
                return "r"
            if re.search(r'\brelays\b', low):
                return "r"
            if 'sdk' in low:
                return "s"
            if any(w in low for w in ('client', 'app', 'signer')):
                return "c"
            return None
    return None


def _classify_row_type(name, table_type):
    """Classify a row as relay ("r"), SDK ("s"), or client ("c")."""
    # SDKs override table type (they appear in "app" tables)
    if name.lower().strip() in KNOWN_SDKS:
        return "s"
    if table_type in ("r", "c", "s"):
        return table_type
    if name.lower().strip() in KNOWN_RELAYS:
        return "r"
    return "c"


def parse_tracker_table(body, issue_number):
    """Parse markdown tables from an issue body. Returns (headers, rows) or None."""
    if not body:
        return None

    lines = body.split('\n')
    tables = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        # Detect separator row: must have at least 2 cells of dashes
        # Handles: ---|---, :---:|:---:, ----|----, etc.
        if re.match(r'^[\s|]*:?-{2,}:?[\s|]*(\|[\s]*:?-{2,}:?[\s|]*)+$', line):
            # The header is the line before
            if i > 0:
                header_line = lines[i - 1].strip()
                sep_line = line

                # Parse header — strip leading/trailing empty cells from pipes
                header_cells = [c.strip() for c in header_line.split('|')]
                # Remove leading/trailing empty strings from | at edges
                if header_cells and header_cells[0] == '':
                    header_cells = header_cells[1:]
                if header_cells and header_cells[-1] == '':
                    header_cells = header_cells[:-1]
                header_cells = [strip_md_link(c) for c in header_cells]

                if len(header_cells) < 2:
                    i += 1
                    continue

                # Parse data rows
                rows = []
                j = i + 1
                while j < len(lines):
                    row_line = lines[j].strip()
                    if not row_line or '|' not in row_line:
                        break
                    row_cells = [c.strip() for c in row_line.split('|')]
                    # Remove leading/trailing empty strings from | at edges
                    if row_cells and row_cells[0] == '':
                        row_cells = row_cells[1:]
                    if row_cells and row_cells[-1] == '':
                        row_cells = row_cells[:-1]

                    if len(row_cells) < 1 or not row_cells[0].strip():
                        print(f"  WARNING: Issue #{issue_number}: skipping malformed row: {row_line[:60]}")
                        j += 1
                        continue

                    # Pad or truncate to match header length
                    while len(row_cells) < len(header_cells):
                        row_cells.append("")
                    row_cells = row_cells[:len(header_cells)]

                    app_name = strip_md_link(row_cells[0])
                    if not app_name:
                        j += 1
                        continue

                    app_url = extract_md_url(row_cells[0])

                    cells = {}
                    for k, h in enumerate(header_cells):
                        if k == 0:
                            continue  # skip app name column
                        cells[h] = parse_status(row_cells[k])

                    row_data = {"a": app_name, "c": cells}
                    if app_url:
                        row_data["u"] = app_url
                    rows.append(row_data)
                    j += 1

                if rows:
                    tables.append({
                        "headers": header_cells,
                        "rows": rows,
                        "header_line_idx": i - 1,
                    })
        i += 1

    if not tables:
        return None

    # Filter to entity tables only (first-col header matches ENTITY_COL_NAMES)
    entity_tables = []
    for t in tables:
        first_col = _normalize_col_header(t["headers"][0]).lower()
        if first_col in ENTITY_COL_NAMES or first_col == "":
            entity_tables.append(t)

    # If no entity tables matched, fall back to first table
    if not entity_tables:
        entity_tables = [tables[0]]

    # Use first entity table's headers as canonical
    canonical = entity_tables[0]
    canon_headers = canonical["headers"]

    # Tag rows in canonical table
    canon_first_col = _normalize_col_header(canonical["headers"][0])
    section_type = _detect_section_type(lines, canonical["header_line_idx"], canon_first_col)
    for row in canonical["rows"]:
        row["tp"] = _classify_row_type(row["a"], section_type)

    all_rows = list(canonical["rows"])

    # Merge additional entity tables
    for t in entity_tables[1:]:
        t_first_col = _normalize_col_header(t["headers"][0])
        t_section = _detect_section_type(lines, t["header_line_idx"], t_first_col)
        # Build column-name mapping from this table's headers to canonical
        col_map = {}  # index in t -> header name in canonical (or None)
        for idx, h in enumerate(t["headers"]):
            if idx == 0:
                continue  # entity name column
            h_low = h.lower().strip()
            for ch in canon_headers:
                if ch.lower().strip() == h_low:
                    col_map[idx] = ch
                    break

        for row in t["rows"]:
            # Remap cells to canonical headers
            new_cells = {}
            for ch in canon_headers[1:]:
                new_cells[ch] = ""
            # Fill matched columns from this table's row
            t_headers = t["headers"]
            for idx, h in enumerate(t_headers):
                if idx == 0:
                    continue
                if idx in col_map:
                    # Re-parse the original cell value
                    new_cells[col_map[idx]] = row["c"].get(h, "")
            new_row = {
                "a": row["a"],
                "c": new_cells,
                "tp": _classify_row_type(row["a"], t_section),
            }
            all_rows.append(new_row)

    return canon_headers, all_rows


# ── App Name Normalization ────────────────────────────────────────────────────

KNOWN_ALIASES = {
    "nos": "Nos", "damus": "Damus", "amethyst": "Amethyst",
    "primal": "Primal", "primal ios": "Primal iOS", "primal android": "Primal Android",
    "primal web": "Primal Web", "coracle": "Coracle", "nostrudel": "noStrudel",
    "gossip": "Gossip", "snort": "Snort", "iris": "Iris",
    "nostur": "Nostur", "yakihonne": "YakiHonne", "habla": "Habla",
    "zapstream": "Zapstream", "highlighter": "Highlighter",
    "notedeck": "Notedeck", "jumble": "Jumble", "ditto": "Ditto",
    "shopstr": "ShopStr", "lume": "Lume", "flotilla": "Flotilla",
    "fountain": "Fountain",
    "ndk": "NDK", "ndk (sdk)": "NDK", "rust-nostr": "rust-nostr", "applesauce": "Applesauce",
    "applesauce sdk": "Applesauce", "nak": "nak", "go-nostr": "go-nostr",
    "nostr-tools": "nostr-tools", "snstr": "SNSTR",
    "minibits": "Minibits", "enuts": "eNuts", "cashu.me": "Cashu.me",
    "kashir": "Kashir", "nutstash": "Nutstash", "harbor": "Harbor",
    "phoenix": "Phoenix", "breez": "Breez", "strike": "Strike",
    "macadamia": "Macadamia", "fedi": "Fedi",
    "blitzwallet": "BlitzWallet", "blitz": "BlitzWallet",
    "ngit-cli": "ngit", "nostrdvm": "NostrDVM",
}


def normalize_app_name(name, seen):
    """Normalize app name: dedup case-insensitive, apply known aliases."""
    name = name.strip()
    if not name:
        return name

    key = name.lower()

    # Check if we've seen this app before (case-insensitive)
    if key in seen:
        return seen[key]

    # Apply known aliases
    if key in KNOWN_ALIASES:
        canonical = KNOWN_ALIASES[key]
    else:
        canonical = name  # keep first-seen casing

    seen[key] = canonical
    return canonical


# ── Issue Categorization ──────────────────────────────────────────────────────

def get_labels(issue):
    """Extract label name strings from an issue."""
    return [l["name"] for l in issue.get("labels", [])]


def categorize_issue(labels):
    """Assign a category based on labels. Returns category string."""
    label_set = {l.lower() for l in labels}

    if "positive-interop" in label_set:
        return "tracker"
    if "relay" in label_set:
        return "Relay Issues"
    if "request-for-comment" in label_set:
        return "RFCs"
    if "best-practice" in label_set:
        return "Best Practices"
    if "nostrci" in label_set or "schemata" in label_set:
        return "nostrCI / Schemata"
    if "bug" in label_set or "pain" in label_set or "unhappy-path" in label_set or "unexpected-behavior" in label_set:
        return "Bugs & Issues"
    if "meta" in label_set:
        return "Meta"
    return "General"


def extract_nip_labels(labels):
    """Extract NIP-related labels."""
    return [l for l in labels if l.lower().startswith("nip-") or l.lower().startswith("nip ")]


def extract_kind_labels(labels):
    """Extract kind-related labels."""
    return [l for l in labels if l.lower().startswith("kind")]


def extract_app_labels(labels):
    """Extract app name labels (labels matching known app names)."""
    known = {
        "damus", "amethyst", "primal", "coracle", "nostrudel", "gossip",
        "snort", "iris", "nostur", "yakihonne", "habla", "zapstream",
        "highlighter", "notedeck", "jumble", "ditto", "shopstr", "lume",
        "flotilla", "fountain", "njump", "alby", "ndk", "nostria",
        "0xchat", "chachi", "voyage", "white-noise", "amber", "zap.stream",
    }
    return [l for l in labels if l.lower() in known]


# ── Main Processing ───────────────────────────────────────────────────────────

def process_issues(issues):
    """Process all issues into structured data."""
    trackers = []
    non_trackers = []
    app_name_seen = {}  # lowercase -> canonical name

    for issue in issues:
        labels = get_labels(issue)
        category = categorize_issue(labels)

        if category == "tracker":
            body = issue.get("body") or ""
            result = parse_tracker_table(body, issue["number"])

            if result:
                headers, rows = result
                # Normalize app names
                for row in rows:
                    row["a"] = normalize_app_name(row["a"], app_name_seen)

                # Check if this tracker covers a relay-tagged NIP
                is_relay_nip = False
                for l in labels:
                    m = re.match(r'nip[-\s](\d+)', l, re.I)
                    if m and int(m.group(1)) in RELAY_TAGGED_NIPS:
                        is_relay_nip = True
                        break

                tracker_data = {
                    "n": issue["number"],
                    "t": issue["title"],
                    "l": [l for l in labels if l != "positive-interop"][:6],
                    "h": headers[1:],  # skip app column
                    "r": rows,
                    "u": issue.get("updatedAt", ""),
                }
                if is_relay_nip:
                    tracker_data["rn"] = True
                trackers.append(tracker_data)
            else:
                print(f"  WARNING: Tracker #{issue['number']} has no parseable table")
                # Still include as tracker but with no data
                is_relay_nip2 = False
                for l in labels:
                    m = re.match(r'nip[-\s](\d+)', l, re.I)
                    if m and int(m.group(1)) in RELAY_TAGGED_NIPS:
                        is_relay_nip2 = True
                        break
                empty_data = {
                    "n": issue["number"],
                    "t": issue["title"],
                    "l": [l for l in labels if l != "positive-interop"][:6],
                    "h": [],
                    "r": [],
                    "u": issue.get("updatedAt", ""),
                }
                if is_relay_nip2:
                    empty_data["rn"] = True
                trackers.append(empty_data)
        else:
            non_trackers.append({
                "n": issue["number"],
                "t": issue["title"],
                "cat": category,
                "labels": labels[:8],
                "nips": extract_nip_labels(labels),
                "kinds": extract_kind_labels(labels),
                "apps": extract_app_labels(labels),
                "created": issue.get("createdAt", ""),
            })

    # Sort trackers by issue number
    trackers.sort(key=lambda t: t["n"])
    # Sort non-trackers by issue number descending (newest first)
    non_trackers.sort(key=lambda t: t["n"], reverse=True)

    print(f"Parsed {len(trackers)} trackers, {len(non_trackers)} non-tracker issues")
    return trackers, non_trackers


# ── HTML Generation ───────────────────────────────────────────────────────────

def render_dashboard(trackers, non_trackers, review_queue=None,
                     app_urls=None, app_stars=None, app_langs=None, changelog=None,
                     schemata_kinds=0, schemata_validators=0,
                     sherlock_fail_pct=0.0, schemata_nips=None):
    """Generate the full self-contained HTML dashboard."""
    build_time = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    build_time_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Compute category counts for filter chips
    cat_counts = {}
    for nt in non_trackers:
        cat = nt["cat"]
        cat_counts[cat] = cat_counts.get(cat, 0) + 1

    data_json = json.dumps(trackers, separators=(',', ':'))
    issues_json = json.dumps(non_trackers, separators=(',', ':'))
    cat_counts_json = json.dumps(cat_counts, separators=(',', ':'))
    review_json = json.dumps(review_queue or [], separators=(',', ':'))
    relay_nips_json = json.dumps(sorted(RELAY_TAGGED_NIPS))
    schemata_nips_json = json.dumps(sorted(schemata_nips or set()))
    urls_json = json.dumps(app_urls or {}, separators=(',', ':'))
    stars_json = json.dumps(app_stars or {}, separators=(',', ':'))
    langs_json = json.dumps(app_langs or {}, separators=(',', ':'))
    platforms_json = json.dumps(APP_PLATFORMS, separators=(',', ':'))
    categories_json = json.dumps(APP_CATEGORIES, separators=(',', ':'))
    changelog_json = json.dumps(changelog or [], separators=(',', ':')).replace('</','<\\/').replace('\u2028','\\u2028').replace('\u2029','\\u2029')

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Nostrability — Interoperability Dashboard</title>
<link rel="alternate" type="application/atom+xml" title="Nostrability Updates" href="feed.xml" />
<style>
  :root {{
    --bg: #0d1117; --surface: #161b22; --surface2: #21262d; --border: #30363d;
    --text: #e6edf3; --text2: #8b949e; --accent: #58a6ff; --green: #3fb950;
    --red: #f85149; --yellow: #d29922; --purple: #bc8cff;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
    background: var(--bg); color: var(--text); line-height: 1.5; }}

  .header {{ background: linear-gradient(135deg, #0d1117 0%, #161b22 100%);
    border-bottom: 1px solid var(--border); padding: 2rem; text-align: center; }}
  .header h1 {{ font-size: 2rem; font-weight: 700; margin-bottom: 0.5rem; }}
  .header h1 span {{ color: var(--accent); }}
  .header .subtitle {{ color: var(--text2); font-size: 0.95rem; }}
  .header .build-time {{ color: var(--text2); font-size: 0.75rem; margin-top: 0.5rem; }}
  .header .build-time a {{ color: var(--accent); text-decoration: none; }}
  .header .build-time a:hover {{ text-decoration: underline; }}
  .freshness-pill {{ display: inline-block; padding: 0.15rem 0.6rem; border-radius: 999px; font-size: 0.75rem;
    font-weight: 600; letter-spacing: 0.02em; }}
  .freshness-green {{ background: rgba(63,185,80,0.15); color: var(--green); }}
  .freshness-yellow {{ background: rgba(210,153,34,0.15); color: var(--yellow); }}
  .freshness-red {{ background: rgba(248,81,73,0.15); color: var(--red); }}

  .stats {{ display: flex; gap: 1rem; justify-content: center; flex-wrap: wrap;
    margin: 1.5rem auto; max-width: 1000px; }}
  .stat {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 1rem 1.5rem; min-width: 120px; text-align: center; }}
  .stat .num {{ font-size: 1.8rem; font-weight: 700; }}
  .stat .label {{ font-size: 0.8rem; color: var(--text2); text-transform: uppercase; letter-spacing: 0.05em; }}
  .stat.green .num {{ color: var(--green); }}
  .stat.red .num {{ color: var(--red); }}
  .stat.yellow .num {{ color: var(--yellow); }}
  .stat.purple .num {{ color: var(--purple); }}
  .stat.blue .num {{ color: var(--accent); }}

  .container {{ max-width: 1400px; margin: 0 auto; padding: 1.5rem; }}

  .tabs {{ display: flex; gap: 0; border-bottom: 1px solid var(--border); margin-bottom: 1.5rem; }}
  .tab {{ padding: 0.75rem 1.5rem; cursor: pointer; color: var(--text2); font-size: 0.9rem;
    border-bottom: 2px solid transparent; transition: all 0.2s; user-select: none; }}
  .tab:hover {{ color: var(--text); }}
  .tab.active {{ color: var(--accent); border-bottom-color: var(--accent); font-weight: 600; }}
  .tab .tab-count {{ font-size: 0.75rem; color: var(--text2); margin-left: 0.3rem; }}

  .search-bar {{ margin-bottom: 1.5rem; }}
  .search-bar input {{ width: 100%; padding: 0.75rem 1rem; background: var(--surface);
    border: 1px solid var(--border); border-radius: 8px; color: var(--text); font-size: 0.95rem;
    outline: none; transition: border-color 0.2s; }}
  .search-bar input:focus {{ border-color: var(--accent); }}
  .search-bar input::placeholder {{ color: var(--text2); }}

  .panel {{ display: none; }}
  .panel.active {{ display: block; }}

  /* Filter chips */
  .filter-chips {{ display: flex; gap: 0.5rem; flex-wrap: wrap; margin-bottom: 1rem; }}
  .chip {{ padding: 0.3rem 0.75rem; border-radius: 999px; font-size: 0.8rem; cursor: pointer;
    background: var(--surface); border: 1px solid var(--border); color: var(--text2);
    transition: all 0.2s; user-select: none; }}
  .chip:hover {{ border-color: var(--accent); color: var(--text); }}
  .chip.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  .chip .chip-count {{ font-size: 0.7rem; opacity: 0.8; margin-left: 0.2rem; }}

  /* Tracker cards */
  .tracker-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(400px, 1fr)); gap: 1rem; }}
  .tracker-card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 1.25rem; cursor: pointer; transition: all 0.2s; }}
  .tracker-card:hover {{ border-color: var(--accent); transform: translateY(-1px); }}
  .tracker-card .card-header {{ display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 0.75rem; }}
  .tracker-card .card-title {{ font-weight: 600; font-size: 0.95rem; line-height: 1.3; }}
  .tracker-card .card-num {{ color: var(--text2); font-size: 0.8rem; white-space: nowrap; margin-left: 0.5rem; }}
  .tracker-card .card-labels {{ display: flex; gap: 0.3rem; flex-wrap: wrap; margin-bottom: 0.75rem; }}
  .label-tag {{ font-size: 0.7rem; padding: 0.15rem 0.5rem; border-radius: 999px;
    background: var(--surface2); color: var(--text2); border: 1px solid var(--border); }}
  .label-tag.nip {{ border-color: var(--accent); color: var(--accent); text-decoration: none; }}
  a.label-tag.nip:hover {{ background: rgba(88,166,255,0.15); }}
  .label-tag.kind {{ border-color: var(--purple); color: var(--purple); }}
  .label-tag.app {{ border-color: var(--green); color: var(--green); }}
  .label-tag.cat {{ border-color: var(--yellow); color: var(--yellow); }}
  .tracker-card .bar-container {{ display: flex; height: 8px; border-radius: 4px; overflow: hidden; background: var(--surface2); }}
  .tracker-card .bar-yes {{ background: var(--green); }}
  .tracker-card .bar-no {{ background: var(--red); }}
  .tracker-card .bar-unk {{ background: var(--yellow); }}
  .tracker-card .bar-other {{ background: var(--purple); }}
  .tracker-card .bar-stats {{ display: flex; gap: 1rem; margin-top: 0.5rem; font-size: 0.75rem; color: var(--text2); }}
  .tracker-card .bar-stats span.g {{ color: var(--green); }}
  .tracker-card .bar-stats span.r {{ color: var(--red); }}
  .tracker-card .bar-stats span.y {{ color: var(--yellow); }}

  /* Detail overlay */
  .detail-overlay {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.7);
    z-index: 100; justify-content: center; align-items: flex-start; padding: 2rem; overflow-y: auto; }}
  .detail-overlay.open {{ display: flex; }}
  .detail-panel {{ background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
    max-width: 900px; width: 100%; padding: 2rem; position: relative; margin-top: 2rem; }}
  .detail-panel .close-btn {{ position: absolute; top: 1rem; right: 1rem; background: none;
    border: none; color: var(--text2); font-size: 1.5rem; cursor: pointer; }}
  .detail-panel .close-btn:hover {{ color: var(--text); }}
  .detail-panel h2 {{ font-size: 1.3rem; margin-bottom: 0.5rem; padding-right: 2rem; }}
  .detail-panel .issue-link {{ color: var(--accent); text-decoration: none; font-size: 0.85rem; }}
  .detail-panel .issue-link:hover {{ text-decoration: underline; }}

  .detail-table {{ width: 100%; border-collapse: collapse; margin-top: 1rem; font-size: 0.85rem; }}
  .detail-table th {{ text-align: left; padding: 0.5rem 0.75rem; border-bottom: 2px solid var(--border);
    color: var(--text2); font-weight: 600; font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.03em; }}
  .detail-table td {{ padding: 0.5rem 0.75rem; border-bottom: 1px solid var(--border); }}
  .detail-table tr:hover td {{ background: var(--surface2); }}
  .cell-y {{ color: var(--green); font-weight: 600; }}
  .cell-n {{ color: var(--red); }}
  .cell-q {{ color: var(--yellow); }}
  .cell-p {{ color: var(--purple); font-size: 0.8rem; }}

  /* App cards */
  .app-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 1rem; }}
  .app-card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 1.25rem; transition: all 0.2s; cursor: pointer; }}
  .app-card:hover {{ border-color: var(--accent); }}
  .app-card .app-name {{ font-weight: 700; font-size: 1.1rem; margin-bottom: 0.25rem;
    display: flex; align-items: center; gap: 0.4rem; flex-wrap: wrap; }}
  .app-card .app-meta {{ color: var(--text2); font-size: 0.8rem; margin-bottom: 0.75rem; }}
  .app-card .app-stars {{ color: var(--yellow); font-size: 0.8rem; font-weight: 600; white-space: nowrap; }}
  .app-card .app-repo {{ color: var(--text2); font-size: 0.75rem; text-decoration: none; display: inline-block;
    max-width: 200px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .app-card .app-repo:hover {{ color: var(--accent); text-decoration: underline; }}
  .platform-badge {{ display: inline-block; font-size: 0.6rem; padding: 0.1rem 0.35rem; border-radius: 999px;
    background: var(--surface2); color: var(--text2); border: 1px solid var(--border); margin-left: 0.15rem; }}
  .category-badge {{ display: inline-block; font-size: 0.6rem; padding: 0.1rem 0.4rem; border-radius: 999px;
    font-weight: 500; margin-left: 0.15rem; white-space: nowrap; }}
  .cat-social {{ background: rgba(30,95,138,0.15); color: #5ba3d9; }}
  .cat-publishing {{ background: rgba(217,119,6,0.15); color: #d4a03a; }}
  .cat-portal {{ background: rgba(107,114,128,0.15); color: #9ca3af; }}
  .cat-websites {{ background: rgba(14,165,233,0.15); color: #38bdf8; }}
  .cat-wiki {{ background: rgba(168,85,247,0.15); color: #c084fc; }}
  .cat-messaging {{ background: rgba(34,197,94,0.15); color: #4ade80; }}
  .cat-media {{ background: rgba(236,72,153,0.15); color: #f472b6; }}
  .cat-streaming {{ background: rgba(239,68,68,0.15); color: #f87171; }}
  .cat-signer {{ background: rgba(139,92,246,0.15); color: #a78bfa; }}
  .cat-wallet {{ background: rgba(245,158,11,0.15); color: #fbbf24; }}
  .cat-commerce {{ background: rgba(249,115,22,0.15); color: #fb923c; }}
  .cat-dev-tools {{ background: rgba(99,102,241,0.15); color: #818cf8; }}
  .cat-app-store {{ background: rgba(20,184,166,0.15); color: #2dd4bf; }}
  .cat-search {{ background: rgba(6,182,212,0.15); color: #22d3ee; }}
  .cat-calendar {{ background: rgba(16,185,129,0.15); color: #34d399; }}
  .cat-blossom {{ background: rgba(244,114,182,0.15); color: #f9a8d4; }}
  .cat-torrents {{ background: rgba(163,163,163,0.15); color: #a3a3a3; }}
  .lang-badge {{ display: inline-block; font-size: 0.6rem; padding: 0.1rem 0.35rem; border-radius: 999px;
    background: color-mix(in srgb, var(--accent) 15%, transparent); color: var(--accent); border: 1px solid color-mix(in srgb, var(--accent) 30%, transparent); margin-left: 0.3rem; }}

  /* Languages tab */
  .lang-card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 1.25rem; margin-bottom: 1rem; transition: border-color 0.3s; }}
  .lang-card.lang-highlighted {{ border-color: var(--accent); box-shadow: 0 0 12px rgba(88,166,255,0.2); }}
  .lang-card-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.75rem;
    padding-bottom: 0.5rem; border-bottom: 1px solid var(--border); }}
  .lang-card-title {{ font-size: 1.1rem; font-weight: 700; color: var(--accent); }}
  .lang-card-count {{ font-size: 0.85rem; color: var(--text2); }}
  .lang-app-list {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 0.4rem; }}
  .lang-app-row {{ display: flex; justify-content: space-between; align-items: center; padding: 0.4rem 0.6rem;
    border-radius: 6px; transition: background 0.15s; }}
  .lang-app-row:hover {{ background: var(--surface2); }}
  .lang-app-name {{ font-size: 0.9rem; font-weight: 500; }}
  .lang-app-stats {{ font-size: 0.75rem; color: var(--text2); white-space: nowrap; }}

  .detail-repo-link {{ color: var(--accent); text-decoration: none; font-size: 0.85rem; margin-right: 1rem; }}
  .detail-repo-link:hover {{ text-decoration: underline; }}
  .app-card .app-trackers {{ display: flex; flex-direction: column; gap: 0.3rem; }}
  .app-tracker-row {{ display: flex; justify-content: space-between; align-items: center;
    font-size: 0.8rem; padding: 0.25rem 0; }}
  .app-tracker-row .tracker-name {{ color: var(--text2); flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .app-tracker-row .tracker-dots {{ display: flex; gap: 3px; }}
  .dot {{ width: 10px; height: 10px; border-radius: 2px; }}
  .dot-y {{ background: var(--green); }}
  .dot-n {{ background: var(--red); }}
  .dot-q {{ background: var(--yellow); }}
  .dot-p {{ background: var(--purple); }}
  .dot-e {{ background: var(--surface2); }}

  /* Issue cards */
  .issue-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(400px, 1fr)); gap: 0.75rem; }}
  .issue-card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 1rem 1.25rem; transition: all 0.2s; text-decoration: none; color: var(--text); display: block; }}
  .issue-card:hover {{ border-color: var(--accent); transform: translateY(-1px); }}
  .issue-card .issue-title {{ font-weight: 600; font-size: 0.9rem; margin-bottom: 0.5rem; line-height: 1.3; }}
  .issue-card .issue-meta {{ display: flex; gap: 0.5rem; flex-wrap: wrap; align-items: center; }}
  .issue-card .issue-num {{ color: var(--text2); font-size: 0.75rem; }}

  /* Sort controls */
  .sort-controls {{ display: flex; gap: 0.5rem; align-items: center; margin-bottom: 1rem; font-size: 0.8rem; color: var(--text2); }}
  .sort-btn {{ padding: 0.2rem 0.6rem; border-radius: 6px; cursor: pointer; background: var(--surface);
    border: 1px solid var(--border); color: var(--text2); font-size: 0.8rem; transition: all 0.2s; }}
  .sort-btn:hover {{ border-color: var(--accent); color: var(--text); }}
  .sort-btn.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}

  /* Matrix */
  .matrix-container {{ overflow-x: auto; }}
  .matrix-table {{ border-collapse: collapse; font-size: 0.75rem; }}
  .matrix-table th {{ padding: 0.3rem 0.5rem; border: 1px solid var(--border); background: var(--surface2);
    font-weight: 600; white-space: nowrap; position: sticky; top: 0; z-index: 2; }}
  .matrix-table th.rotated {{ writing-mode: vertical-lr; text-orientation: mixed; transform: rotate(180deg);
    height: 260px; font-size: 0.65rem; padding: 0.3rem 0.2rem; white-space: nowrap;
    cursor: default; max-width: 28px; }}
  .matrix-table th.app-header {{ position: sticky; left: 0; z-index: 3; background: var(--surface2);
    min-width: 120px; text-align: left; }}
  .matrix-table td {{ padding: 0.3rem; border: 1px solid var(--border); text-align: center;
    width: 28px; height: 28px; cursor: pointer; }}
  .matrix-table td.app-cell {{ position: sticky; left: 0; background: var(--surface); text-align: left;
    padding: 0.3rem 0.5rem; font-weight: 500; white-space: nowrap; z-index: 1; }}
  .m-y {{ background: rgba(63,185,80,0.25); }}
  .m-n {{ background: rgba(248,81,73,0.15); }}
  .m-q {{ background: rgba(210,153,34,0.2); }}
  .m-p {{ background: rgba(188,140,255,0.15); }}

  /* Entity type badges */
  .entity-badge {{ display: inline-block; font-size: 0.65rem; padding: 0.1rem 0.4rem; border-radius: 999px;
    font-weight: 600; letter-spacing: 0.03em; vertical-align: middle; margin-left: 0.3rem; }}
  .entity-badge.relay {{ background: rgba(0,188,212,0.15); color: #00bcd4; }}
  .entity-badge.sdk {{ background: rgba(240,136,62,0.15); color: #f0883e; }}
  .stat.cyan .num {{ color: #00bcd4; }}
  tr.type-divider td {{ background: rgba(0,188,212,0.08); font-size: 0.75rem; color: #00bcd4;
    text-transform: uppercase; letter-spacing: 0.08em; padding: 0.6rem 0.75rem; font-weight: 700;
    border-top: 2px solid rgba(0,188,212,0.3); border-bottom: 1px solid var(--border); text-align: left; }}
  .relay-nip-dot {{ display: inline-block; width: 6px; height: 6px; border-radius: 50%;
    background: #00bcd4; margin-left: 4px; vertical-align: middle; }}
  .matrix-table th.relay-nip {{ border-bottom: 2px solid #00bcd4; }}
  .label-tag.relay-nip {{ border-color: #00bcd4; color: #00bcd4; }}
  .relay-nip-badge {{ display: inline-block; font-size: 0.6rem; padding: 0.05rem 0.35rem; border-radius: 999px;
    background: rgba(0,188,212,0.15); color: #00bcd4; font-weight: 600; margin-left: 0.3rem; vertical-align: middle; }}
  .relay-gap {{ color: #f85149; font-size: 0.7rem; margin-left: 0.3rem; }}

  /* Matrix filters */
  .matrix-filters {{ margin-bottom: 1rem; }}
  .matrix-filters .filter-section {{ margin-bottom: 0.75rem; }}
  .matrix-filters .filter-label {{ font-size: 0.75rem; color: var(--text2); text-transform: uppercase;
    letter-spacing: 0.05em; margin-bottom: 0.4rem; display: block; }}
  .matrix-filters .filter-chips {{ display: flex; gap: 0.4rem; flex-wrap: wrap; }}
  .matrix-col-hidden {{ display: none !important; }}

  /* Cross-tab results */
  .cross-tab-results {{ margin-top: 2rem; }}
  .cross-tab-section {{ margin-bottom: 1.5rem; }}
  .cross-tab-section .cross-tab-header {{ font-size: 0.8rem; color: var(--text2); text-transform: uppercase;
    letter-spacing: 0.05em; margin-bottom: 0.75rem; padding-bottom: 0.5rem; border-top: 1px solid var(--border);
    padding-top: 1rem; display: flex; align-items: center; gap: 0.5rem; cursor: pointer; }}
  .cross-tab-section .cross-tab-header:hover {{ color: var(--accent); }}
  .cross-tab-section .cross-tab-header .cross-tab-count {{ font-size: 0.7rem; color: var(--text2);
    background: var(--surface2); padding: 0.1rem 0.4rem; border-radius: 999px; }}

  .empty-state {{ text-align: center; padding: 3rem; color: var(--text2); }}

  /* Review queue — floating side drawer */
  .review-fab {{ position: fixed; bottom: 1.5rem; right: 1.5rem; z-index: 90;
    width: 40px; height: 40px; border-radius: 10px; border: 1px solid var(--yellow);
    background: var(--surface); color: var(--yellow); font-size: 0.85rem; cursor: pointer;
    display: flex; align-items: center; justify-content: center; transition: all 0.2s;
    box-shadow: 0 2px 8px rgba(0,0,0,0.4); }}
  .review-fab:hover {{ background: var(--surface2); transform: scale(1.05); }}
  .review-fab .fab-badge {{ position: absolute; top: -4px; right: -4px; background: var(--yellow);
    color: var(--bg); font-size: 0.6rem; font-weight: 700; width: 16px; height: 16px;
    border-radius: 50%; display: flex; align-items: center; justify-content: center; }}
  .review-fab.hidden {{ display: none; }}

  .review-drawer {{ position: fixed; top: 0; right: -360px; width: 350px; height: 100vh;
    z-index: 200; background: var(--surface); border-left: 1px solid var(--border);
    box-shadow: -4px 0 20px rgba(0,0,0,0.5); transition: right 0.25s ease;
    display: flex; flex-direction: column; }}
  .review-drawer.open {{ right: 0; }}
  .review-drawer-header {{ display: flex; justify-content: space-between; align-items: center;
    padding: 1rem 1.25rem; border-bottom: 1px solid var(--border); flex-shrink: 0; }}
  .review-drawer-header .rd-title {{ font-weight: 600; font-size: 0.9rem; color: var(--yellow); }}
  .review-drawer-header .rd-close {{ background: none; border: none; color: var(--text2);
    font-size: 1.3rem; cursor: pointer; padding: 0 0.25rem; }}
  .review-drawer-header .rd-close:hover {{ color: var(--text); }}
  .review-drawer-body {{ flex: 1; overflow-y: auto; padding: 0.75rem 1.25rem; }}
  .review-item {{ padding: 0.75rem 0; border-bottom: 1px solid var(--border); }}
  .review-item:last-child {{ border-bottom: none; }}
  .review-item .ri-top {{ display: flex; gap: 0.5rem; align-items: baseline; margin-bottom: 0.3rem; }}
  .review-item .ri-issue {{ color: var(--accent); text-decoration: none; font-weight: 600; font-size: 0.8rem; }}
  .review-item .ri-issue:hover {{ text-decoration: underline; }}
  .review-item .ri-app {{ color: var(--text); font-weight: 500; font-size: 0.8rem; }}
  .review-item .ri-evidence {{ color: var(--text2); font-size: 0.75rem; margin-bottom: 0.3rem; }}
  .review-item .ri-action {{ color: var(--yellow); font-size: 0.75rem; line-height: 1.4; }}
  .review-scrim {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.3);
    z-index: 199; }}
  .review-scrim.open {{ display: block; }}

  /* Recency badges */
  .recent-badge {{ display: inline-block; font-size: 0.6rem; padding: 0.1rem 0.4rem; border-radius: 999px;
    background: rgba(63,185,80,0.15); color: var(--green); font-weight: 700; margin-left: 0.3rem;
    letter-spacing: 0.03em; }}

  /* What's New tab */
  .whats-new-timeline {{ max-width: 800px; }}
  .wn-item {{ display: flex; gap: 1rem; padding: 1rem 0; border-bottom: 1px solid var(--border); }}
  .wn-date {{ min-width: 80px; color: var(--text2); font-size: 0.8rem; white-space: nowrap; padding-top: 0.1rem; }}
  .wn-body {{ flex: 1; }}
  .wn-title {{ font-weight: 600; font-size: 0.9rem; margin-bottom: 0.25rem; cursor: pointer; }}
  .wn-title:hover {{ color: var(--accent); }}
  .wn-detail {{ color: var(--text2); font-size: 0.8rem; }}
  .wn-period-chips {{ display: flex; gap: 0.5rem; margin-bottom: 1.5rem; }}

  @media (max-width: 600px) {{
    .tracker-grid, .app-grid, .issue-grid {{ grid-template-columns: 1fr; }}
    .stats {{ gap: 0.5rem; }}
    .stat {{ min-width: 100px; padding: 0.75rem; }}
    .stat .num {{ font-size: 1.3rem; }}
    .tabs {{ overflow-x: auto; }}
  }}
</style>
</head>
<body>
<div class="header">
  <h1><span>nostrability</span> interoperability dashboard</h1>
  <p class="subtitle">Live overview of Nostr app compatibility across NIPs and protocols</p>
  <div class="stats" id="stats-bar"></div>
  <p class="build-time"><span class="freshness-pill" id="freshness-pill" title="{build_time}" data-iso="{build_time_iso}"></span> · <a href="https://github.com/{REPO}">GitHub</a> · <a href="https://github.com/nostr-protocol/nips/">NIPs</a> · <a href="https://nostrhub.io/">NostrHub</a> · <a href="https://nostrability.github.io/sherlock/">Sherlock</a></p>
</div>

<div class="container">
  <div class="tabs" id="tab-bar">
    <div class="tab active" data-tab="trackers">Trackers <span class="tab-count" id="tc-trackers"></span></div>
    <div class="tab" data-tab="apps">Apps <span class="tab-count" id="tc-apps"></span></div>
    <div class="tab" data-tab="issues">Issues <span class="tab-count" id="tc-issues"></span></div>
    <div class="tab" data-tab="languages">Languages</div>
    <div class="tab" data-tab="matrix">Matrix</div>
    <div class="tab" data-tab="stars">Stars</div>
    <div class="tab" data-tab="whats-new">What's New</div>
  </div>

  <div class="search-bar">
    <input type="text" id="search" placeholder="Search trackers, apps, NIPs, or issues..." />
  </div>

  <div class="panel active" id="p-trackers">
    <div class="tracker-grid" id="tracker-grid"></div>
    <div class="cross-tab-results" id="cross-trackers"></div>
  </div>

  <div class="panel" id="p-apps">
    <div class="filter-chips" id="entity-chips"></div>
    <div class="filter-chips" id="category-chips"></div>
    <div class="filter-chips" id="platform-chips"></div>
    <div class="sort-controls">
      Sort:
      <span class="sort-btn active" data-sort="trackers">Most trackers</span>
      <span class="sort-btn" data-sort="stars">Most &#x2B50;</span>
      <span class="sort-btn" data-sort="yes">Most &#x2705;</span>
      <span class="sort-btn" data-sort="alpha">A-Z</span>
    </div>
    <div class="app-grid" id="app-grid"></div>
    <div class="cross-tab-results" id="cross-apps"></div>
  </div>

  <div class="panel" id="p-issues">
    <div class="filter-chips" id="issue-chips"></div>
    <div class="issue-grid" id="issue-grid"></div>
    <div class="cross-tab-results" id="cross-issues"></div>
  </div>

  <div class="panel" id="p-languages">
    <div class="filter-chips" id="lang-entity-chips"></div>
    <div id="languages-grid"></div>
  </div>

  <div class="panel" id="p-matrix">
    <div class="sort-controls" id="matrix-mode-toggle"></div>
    <div class="matrix-filters" id="matrix-filters"></div>
    <div class="matrix-container" id="matrix-container"></div>
  </div>

  <div class="panel" id="p-stars">
    <div style="max-width:900px;margin:0 auto">
      <h3 style="margin-bottom:0.5rem;font-size:1rem">GitHub Stars Distribution</h3>
      <p style="color:var(--text2);font-size:0.8rem;margin-bottom:1.5rem">Long-tail distribution of GitHub stars across tracked Nostr implementations</p>
      <div id="stars-chart-wrap" style="position:relative"><canvas id="stars-chart"></canvas></div>
      <div id="stars-summary" style="margin-top:1rem;font-size:0.8rem;color:var(--text2)"></div>
    </div>
  </div>

  <div class="panel" id="p-whats-new" style="padding-bottom:12rem">
    <div class="wn-period-chips" id="wn-chips"></div>
    <div class="whats-new-timeline" id="whats-new-timeline"></div>
    <p style="margin-top:1.5rem;font-size:0.8rem;color:var(--text2)">
      <a href="feed.xml" style="color:var(--accent);text-decoration:none">&#x1F4E1; Atom feed</a> &mdash;
      subscribe for updates in your feed reader or bridge to Nostr via
      <a href="https://github.com/Asone/nostrss" style="color:var(--accent);text-decoration:none" target="_blank" rel="noopener">nostrss</a>
      <br/>
      <a href="https://github.com/nostr-protocol/nips/" style="color:var(--accent);text-decoration:none" target="_blank" rel="noopener">NIPs</a> &middot;
      <a href="https://nostrhub.io/" style="color:var(--accent);text-decoration:none" target="_blank" rel="noopener">NostrHub</a> &middot;
      <a href="https://github.com/hzrd149/blossom" style="color:var(--accent);text-decoration:none" target="_blank" rel="noopener">Blossom</a> &middot;
      <a href="https://github.com/marmot-protocol/marmot" style="color:var(--accent);text-decoration:none" target="_blank" rel="noopener">Marmot</a> &middot;
      <a href="https://nostrability.github.io/sherlock/" style="color:var(--accent);text-decoration:none" target="_blank" rel="noopener">Sherlock</a>
    </p>
  </div>
</div>

<div class="detail-overlay" id="detail-overlay">
  <div class="detail-panel">
    <button class="close-btn" onclick="closeDetail()">&times;</button>
    <h2 id="detail-title"></h2>
    <div style="display:flex;gap:0.5rem;align-items:center;flex-wrap:wrap;margin-top:0.25rem">
      <a class="detail-repo-link" id="detail-repo-link" href="#" target="_blank" style="display:none">&#x2197; View repo</a>
      <a class="issue-link" id="detail-link" href="#" target="_blank">View on GitHub &#x2192;</a>
      <a class="issue-link" id="detail-schema-link" href="#" target="_blank" style="display:none;color:#e0a0ff">View schemas &#x2192;</a>
    </div>
    <table class="detail-table" id="detail-table"></table>
  </div>
</div>

<div class="detail-overlay" id="nip-overlay">
  <div class="detail-panel" style="max-width:600px">
    <button class="close-btn" onclick="closeNipOverlay()">&times;</button>
    <h2>Tracked NIPs</h2>
    <div id="nip-list" style="margin-top:1rem;columns:2;column-gap:1.5rem"></div>
  </div>
</div>

<button class="review-fab hidden" id="review-fab" onclick="openReviewDrawer()" title="Review Queue">
  &#x270E;<span class="fab-badge" id="fab-badge"></span>
</button>
<div class="review-scrim" id="review-scrim" onclick="closeReviewDrawer()"></div>
<div class="review-drawer" id="review-drawer">
  <div class="review-drawer-header">
    <span class="rd-title">Review Queue</span>
    <button class="rd-close" onclick="closeReviewDrawer()">&times;</button>
  </div>
  <div class="review-drawer-body" id="review-drawer-body"></div>
</div>

<script>
const DATA = {data_json};
const ISSUES = {issues_json};
const CAT_COUNTS = {cat_counts_json};
const REVIEW_QUEUE = {review_json};
const RELAY_NIPS = new Set({relay_nips_json});
const APP_URLS = {urls_json};
const APP_STARS = {stars_json};
const APP_LANGS = {langs_json};
const APP_PLATFORMS = {platforms_json};
const APP_CATEGORIES = {categories_json};
const ISSUE_BASE = "{ISSUE_URL_BASE}";
const SCHEMATA_KINDS = {schemata_kinds};
const SCHEMATA_VALIDATORS = {schemata_validators};
const SCHEMATA_URL = "https://github.com/nostrability/schemata";
const SCHEMATA_NIPS = new Set({schemata_nips_json});
const SHERLOCK_FAIL_PCT = {sherlock_fail_pct};
const SHERLOCK_URL = "https://nostrability.github.io/sherlock/";

// ── Stats ──
let sYes=0, sNo=0, sUnk=0;
DATA.forEach(t => t.r.forEach(r => Object.values(r.c).forEach(v => {{
  if(v==='y') sYes++; else if(v==='n') sNo++; else if(v==='?') sUnk++;
}})));
const clientSet = new Set();
const relaySet = new Set();
const sdkSet = new Set();
DATA.forEach(t => t.r.forEach(r => {{
  const key = r.a.toLowerCase();
  if(r.tp === 'r') relaySet.add(key);
  else if(r.tp === 's') sdkSet.add(key);
  else clientSet.add(key);
}}));
const appSet = new Set([...clientSet, ...relaySet, ...sdkSet]);

// Count unique NIPs and kinds across trackers
const nipSet = new Set();
const kindSet = new Set();
DATA.forEach(t => {{
  (t.l || []).forEach(l => {{
    const low = l.toLowerCase();
    if(low.startsWith('nip-') || low.startsWith('nip ')) nipSet.add(low.replace(/\\s+/g,'-'));
    if(low.startsWith('kind')) kindSet.add(low);
  }});
}});
ISSUES.forEach(i => {{
  (i.nips || []).forEach(l => nipSet.add(l.toLowerCase().replace(/\\s+/g,'-')));
  (i.kinds || []).forEach(l => kindSet.add(l.toLowerCase()));
}});

let statsHtml =
  '<div class="stat blue" style="cursor:pointer" onclick="switchToTab(\\x27trackers\\x27)"><div class="num">'+DATA.length+'</div><div class="label">Trackers</div></div>' +
  '<div class="stat purple" style="cursor:pointer" onclick="switchToTab(\\x27apps\\x27);setEntityFilter(\\x27c\\x27)"><div class="num">'+clientSet.size+'</div><div class="label">Clients</div></div>';
if(relaySet.size > 0) {{
  statsHtml += '<div class="stat cyan" style="cursor:pointer" onclick="switchToTab(\\x27apps\\x27);setEntityFilter(\\x27r\\x27)"><div class="num">'+relaySet.size+'</div><div class="label">Relays</div></div>';
}}
if(sdkSet.size > 0) {{
  statsHtml += '<div class="stat" style="cursor:pointer" onclick="switchToTab(\\x27apps\\x27);setEntityFilter(\\x27s\\x27)"><div class="num" style="color:#f0883e">'+sdkSet.size+'</div><div class="label">SDKs</div></div>';
}}
statsHtml +=
  '<div class="stat green" style="cursor:pointer" onclick="switchToTab(\\x27apps\\x27);setAppSort(\\x27yes\\x27)"><div class="num">'+sYes+'</div><div class="label">Verified</div></div>' +
  '<div class="stat red" style="cursor:pointer" onclick="switchToTab(\\x27apps\\x27);setAppSort(\\x27yes\\x27)"><div class="num">'+sNo+'</div><div class="label">Missing</div></div>' +
  '<div class="stat yellow" style="cursor:pointer" onclick="openReviewDrawer()"><div class="num">'+sUnk+'</div><div class="label">Unknown</div></div>';
if(nipSet.size > 0) {{
  statsHtml += '<div class="stat" style="cursor:pointer" onclick="openNipOverlay()"><div class="num">'+nipSet.size+'</div><div class="label">NIPs</div></div>';
}}
if(kindSet.size > 0) {{
  statsHtml += '<div class="stat"><div class="num">'+kindSet.size+'</div><div class="label">Kinds</div></div>';
}}
statsHtml += '<div class="stat" style="cursor:pointer" onclick="switchToTab(\\x27issues\\x27)"><div class="num">'+ISSUES.length+'</div><div class="label">Issues</div></div>';
if(SCHEMATA_KINDS > 0) {{
  statsHtml += '<div class="stat" style="cursor:pointer" onclick="window.open(SCHEMATA_URL,\\x27_blank\\x27)"><div class="num" style="color:#e0a0ff">'+SCHEMATA_KINDS+'</div><div class="label">Schemas</div></div>';
}}
if(SCHEMATA_VALIDATORS > 0) {{
  statsHtml += '<div class="stat" style="cursor:pointer" onclick="window.open(SCHEMATA_URL+\\x27/blob/master/VALIDATORS.md\\x27,\\x27_blank\\x27)"><div class="num" style="color:#e0a0ff">'+SCHEMATA_VALIDATORS+'</div><div class="label">Validators</div></div>';
}}
if(SHERLOCK_FAIL_PCT >= 0) {{
  var failColor = SHERLOCK_FAIL_PCT === 0 ? '#58d68d' : SHERLOCK_FAIL_PCT <= 5 ? '#f4d03f' : '#e74c3c';
  statsHtml += '<div class="stat" style="cursor:pointer" onclick="window.open(SHERLOCK_URL,\\x27_blank\\x27)"><div class="num" style="color:'+failColor+'">'+SHERLOCK_FAIL_PCT+'%</div><div class="label">Schema Fail</div></div>';
}}
document.getElementById('stats-bar').innerHTML = statsHtml;

document.getElementById('tc-trackers').textContent = '(' + DATA.length + ')';
document.getElementById('tc-apps').textContent = '(' + appSet.size + ')';
document.getElementById('tc-issues').textContent = '(' + ISSUES.length + ')';

// ── Tabs ──
document.querySelectorAll('.tab').forEach(tab => {{
  tab.addEventListener('click', () => {{
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    tab.classList.add('active');
    document.getElementById('p-' + tab.dataset.tab).classList.add('active');
    renderCrossTabResults(document.getElementById('search').value);
  }});
}});

// ── Escape HTML ──
function esc(s) {{ const d = document.createElement('div'); d.textContent = s; return d.innerHTML; }}

// ── NIP helpers ──
function nipUrl(label) {{
  const m = label.match(/nip[-\\s](\\d+)/i);
  return m ? 'https://github.com/nostr-protocol/nips/blob/master/'+m[1].padStart(2,'0')+'.md' : null;
}}
function prioritizeLabels(labels, max) {{
  if(!labels || !labels.length) return [];
  const nips = labels.filter(l => /^nip-\\d/.test(l));
  const rest = labels.filter(l => !/^nip-\\d/.test(l) && l !== 'positive-interop' && l !== 'nip');
  return nips.concat(rest).slice(0, max);
}}
function labelTag(l) {{
  let cls = 'label-tag';
  const isNip = l.startsWith('nip-') || l.startsWith('nip ');
  const isKind = l.startsWith('kind');
  if(isNip) cls += ' nip';
  else if(isKind) cls += ' kind';
  const inner = esc(l);
  if(isNip) {{
    return '<span class="'+cls+'" style="cursor:pointer" data-nip-filter="'+esc(l)+'">'+inner+'</span>';
  }}
  return '<span class="'+cls+'">'+inner+'</span>';
}}

// ── Time helpers ──
function timeAgo(iso) {{
  if(!iso) return '';
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff/60000);
  if(mins < 60) return mins+'m ago';
  const hrs = Math.floor(mins/60);
  if(hrs < 24) return hrs+'h ago';
  const days = Math.floor(hrs/24);
  if(days < 30) return days+'d ago';
  const months = Math.floor(days/30);
  if(months < 12) return months+'mo ago';
  return Math.floor(months/12)+'y ago';
}}

// ── Tracker Rendering ──
function renderTrackers(filter) {{
  const grid = document.getElementById('tracker-grid');
  const fl = (filter||'').toLowerCase();
  const filtered = DATA.filter(t => {{
    if(!fl) return true;
    return t.t.toLowerCase().includes(fl) || t.l.some(l => l.toLowerCase().includes(fl))
      || t.r.some(r => r.a.toLowerCase().includes(fl));
  }});

  if(!filtered.length) {{ grid.innerHTML = '<div class="empty-state">No trackers match your search</div>'; return; }}

  grid.innerHTML = filtered.map(t => {{
    let y=0,n=0,q=0,p=0;
    t.r.forEach(r => Object.values(r.c).forEach(v => {{
      if(v==='y') y++; else if(v==='n') n++; else if(v==='?') q++; else if(v==='p') p++;
    }}));
    const total = y+n+q+p || 1;
    const labels = prioritizeLabels(t.l, 5).map(l => labelTag(l)).join('');
    const title = esc(t.t.replace(/positive interoperability( tracker)?/gi,'').replace(/tracker/gi,'').trim());
    const nC = t.r.filter(r => r.tp === 'c').length;
    const nS = t.r.filter(r => r.tp === 's').length;
    const nR = t.r.filter(r => r.tp === 'r').length;
    let countParts = [];
    if(nC > 0) countParts.push(nC + ' apps');
    if(nS > 0) countParts.push(nS + ' SDKs');
    if(nR > 0) countParts.push(nR + ' relays');
    const countLabel = countParts.join(', ') || t.r.length + ' entries';
    const rnBadge = t.rn ? '<span class="relay-nip-badge">relay NIP</span>' : '';
    const rnGap = (t.rn && nR === 0 && t.r.length > 0) ? '<span class="relay-gap">0 relay rows</span>' : '';
    const recentMs = 7*24*60*60*1000;
    const isRecent = t.u && (Date.now() - new Date(t.u).getTime()) < recentMs;
    const recentBadge = isRecent ? ' <span class="recent-badge">UPDATED</span>' : '';
    return '<div class="tracker-card" onclick="openDetail('+t.n+')">' +
      '<div class="card-header"><span class="card-title">'+title+rnBadge+rnGap+'</span>' +
      '<span class="card-num">'+recentBadge+'#'+t.n+' \\u00b7 '+countLabel+'</span></div>' +
      '<div class="card-labels">'+labels+'</div>' +
      '<div class="bar-container">' +
      '<div class="bar-yes" style="width:'+(y/total*100)+'%"></div>' +
      '<div class="bar-no" style="width:'+(n/total*100)+'%"></div>' +
      '<div class="bar-unk" style="width:'+(q/total*100)+'%"></div>' +
      '<div class="bar-other" style="width:'+(p/total*100)+'%"></div>' +
      '</div>' +
      '<div class="bar-stats"><span class="g">'+y+' \\u2705</span><span class="r">'+n+' \\u274c</span><span class="y">'+q+' ?</span>' +
      (t.u ? '<span style="margin-left:auto">'+timeAgo(t.u)+'</span>' : '') +
      '</div>' +
      '</div>';
  }}).join('');
}}

// ── App Rendering ──
let appSort = 'trackers';
let activeEntityFilter = null; // null = all, 'c' = clients, 'r' = relays
let activeCategoryFilter = null; // null = all, or category string
let activePlatformFilter = null; // null = all, 'web', 'ios', 'android', 'desktop', 'server'

function fmtStars(n) {{ if(n>=1000) return (n/1000).toFixed(n>=10000?0:1).replace(/\\.0$/,'')+'k'; return String(n); }}

function buildAppMap() {{
  const appMap = {{}};
  DATA.forEach(t => t.r.forEach(r => {{
    const key = r.a.toLowerCase();
    if(!appMap[key]) appMap[key] = {{name: r.a, trackers: [], relayVotes: 0, clientVotes: 0, sdkVotes: 0, urls: []}};
    const INFO_COLS2 = ['caching','comment','...'];
    const vals = Object.entries(r.c).filter(([k])=>!INFO_COLS2.includes(k.toLowerCase().trim())).map(([,v])=>v);
    appMap[key].trackers.push({{
      n: t.n, title: t.t.replace(/positive interoperability( tracker)?/gi,'').replace(/tracker/gi,'').trim(),
      cells: vals
    }});
    if(r.tp === 'r') appMap[key].relayVotes++;
    else if(r.tp === 's') appMap[key].sdkVotes++;
    else appMap[key].clientVotes++;
    if(r.u) appMap[key].urls.push(r.u);
  }}));
  // Determine final type, attach stars/platform/url per entity
  Object.values(appMap).forEach(a => {{
    a.isRelay = a.relayVotes > a.clientVotes && a.relayVotes > a.sdkVotes;
    a.isSdk = a.sdkVotes > a.clientVotes && a.sdkVotes > a.relayVotes;
    const key = a.name.toLowerCase();
    a.stars = APP_STARS[key] || 0;
    a.lang = APP_LANGS[key] || '';
    a.platforms = APP_PLATFORMS[key] || [];
    a.category = APP_CATEGORIES[key] || null;
    // Best URL: prefer APP_URLS (has fallbacks), then extracted URLs
    const ghUrl = (a.urls||[]).find(u => u.includes('github.com'));
    a.url = APP_URLS[key] || ghUrl || (a.urls||[])[0] || null;
  }});
  return appMap;
}}

function renderEntityChips() {{
  const chips = document.getElementById('entity-chips');
  const allCount = appSet.size;
  const cCount = clientSet.size;
  const rCount = relaySet.size;
  const sCount = sdkSet.size;
  if(rCount === 0 && sCount === 0) {{ chips.innerHTML = ''; return; }}
  chips.innerHTML =
    '<span class="chip'+(activeEntityFilter===null?' active':'')+'" data-entity="all">All <span class="chip-count">'+allCount+'</span></span>' +
    '<span class="chip'+(activeEntityFilter==='c'?' active':'')+'" data-entity="c">Clients <span class="chip-count">'+cCount+'</span></span>' +
    (rCount > 0 ? '<span class="chip'+(activeEntityFilter==='r'?' active':'')+'" data-entity="r">Relays <span class="chip-count">'+rCount+'</span></span>' : '') +
    (sCount > 0 ? '<span class="chip'+(activeEntityFilter==='s'?' active':'')+'" data-entity="s">SDKs <span class="chip-count">'+sCount+'</span></span>' : '');
  chips.querySelectorAll('.chip').forEach(chip => {{
    chip.addEventListener('click', () => {{
      const e = chip.dataset.entity;
      activeEntityFilter = e === 'all' ? null : e;
      renderEntityChips();
      renderApps(document.getElementById('search').value);
    }});
  }});
}}

function renderPlatformChips() {{
  const chips = document.getElementById('platform-chips');
  const appMap = buildAppMap();
  const allApps = Object.values(appMap);
  const knownPlats = ['web','ios','android','desktop','server'];
  const platLabels = {{web:'Web',ios:'iOS',android:'Android',desktop:'Desktop',server:'Server'}};
  const platCounts = {{}};
  knownPlats.forEach(p => {{ platCounts[p] = 0; }});
  allApps.forEach(a => (a.platforms||[]).forEach(p => {{ if(platCounts[p]!==undefined) platCounts[p]++; }}));
  const totalWithPlat = allApps.filter(a => a.platforms && a.platforms.length > 0).length;
  if(totalWithPlat === 0) {{ chips.innerHTML = ''; return; }}
  const activePlats = knownPlats.filter(p => platCounts[p] > 0);
  chips.innerHTML =
    '<span class="chip'+(activePlatformFilter===null?' active':'')+'" data-plat="all">All</span>' +
    activePlats.map(p =>
      '<span class="chip'+(activePlatformFilter===p?' active':'')+'" data-plat="'+p+'">'+platLabels[p]+' <span class="chip-count">'+platCounts[p]+'</span></span>'
    ).join('');
  chips.querySelectorAll('.chip').forEach(chip => {{
    chip.addEventListener('click', () => {{
      const p = chip.dataset.plat;
      activePlatformFilter = p === 'all' ? null : p;
      renderPlatformChips();
      renderApps(document.getElementById('search').value);
    }});
  }});
}}

// ── Languages Tab ──
let langEntityFilter = null; // null = all, 'c' = clients, 'r' = relays, 's' = sdks
let highlightedLang = null;
let languagesRendered = false;

function setLangEntityFilter(type) {{
  langEntityFilter = type;
  renderLanguages();
}}

function highlightLang(lang) {{
  highlightedLang = lang;
  renderLanguages();
  // Scroll to the highlighted language card
  setTimeout(() => {{
    const el = document.querySelector('.lang-card[data-lang="'+lang+'"]');
    if(el) el.scrollIntoView({{behavior:'smooth',block:'center'}});
  }}, 50);
}}

function renderLangEntityChips() {{
  const chips = document.getElementById('lang-entity-chips');
  chips.innerHTML =
    '<span class="chip'+(langEntityFilter===null?' active':'')+'" data-lent="all">All</span>' +
    '<span class="chip'+(langEntityFilter==='c'?' active':'')+'" data-lent="c">Clients</span>' +
    (relaySet.size > 0 ? '<span class="chip'+(langEntityFilter==='r'?' active':'')+'" data-lent="r">Relays</span>' : '') +
    (sdkSet.size > 0 ? '<span class="chip'+(langEntityFilter==='s'?' active':'')+'" data-lent="s">SDKs</span>' : '');
  chips.querySelectorAll('.chip').forEach(chip => {{
    chip.addEventListener('click', () => {{
      const e = chip.dataset.lent;
      langEntityFilter = e === 'all' ? null : e;
      renderLangEntityChips();
      renderLanguages();
    }});
  }});
}}

function renderLanguages() {{
  languagesRendered = true;
  const grid = document.getElementById('languages-grid');
  const appMap = buildAppMap();
  let apps = Object.values(appMap).filter(a => a.lang);

  if(langEntityFilter) apps = apps.filter(a =>
    langEntityFilter === 'r' ? a.isRelay :
    langEntityFilter === 's' ? a.isSdk :
    !a.isRelay && !a.isSdk);

  // Group by language
  const byLang = {{}};
  apps.forEach(a => {{
    if(!byLang[a.lang]) byLang[a.lang] = [];
    byLang[a.lang].push(a);
  }});

  // Sort languages by app count descending
  const sorted = Object.entries(byLang).sort((a,b) => b[1].length - a[1].length);

  if(!sorted.length) {{ grid.innerHTML = '<div class="empty-state">No apps with language data</div>'; return; }}

  grid.innerHTML = sorted.map(([lang, langApps]) => {{
    // Sort apps within language by stars descending
    langApps.sort((a,b) => (b.stars||0) - (a.stars||0));
    const isHighlighted = highlightedLang === lang;
    const appRows = langApps.map(a => {{
      const entityBadge = a.isRelay ? '<span class="entity-badge relay">relay</span>'
                        : a.isSdk ? '<span class="entity-badge sdk">sdk</span>' : '';
      const starsHtml = a.stars > 0 ? '<span class="app-stars">\\u2B50 '+fmtStars(a.stars)+'</span>' : '';
      const totalY = a.trackers.reduce((s,t) => s+t.cells.filter(c=>c==='y').length, 0);
      const totalN = a.trackers.reduce((s,t) => s+t.cells.filter(c=>c==='n').length, 0);
      return '<div class="lang-app-row" style="cursor:pointer" onclick="openAppDetail(\\x27'+esc(a.name)+'\\x27)">' +
        '<span class="lang-app-name">'+esc(a.name)+entityBadge+starsHtml+'</span>' +
        '<span class="lang-app-stats">'+a.trackers.length+' trackers \\u00b7 ' +
        '<span style="color:var(--green)">'+totalY+'\\u2705</span> ' +
        '<span style="color:var(--red)">'+totalN+'\\u274c</span></span>' +
        '</div>';
    }}).join('');

    return '<div class="lang-card'+(isHighlighted?' lang-highlighted':'')+'" data-lang="'+esc(lang)+'">' +
      '<div class="lang-card-header">' +
      '<span class="lang-card-title">'+esc(lang)+'</span>' +
      '<span class="lang-card-count">'+langApps.length+' '+(langApps.length===1?'project':'projects')+'</span>' +
      '</div>' +
      '<div class="lang-app-list">'+appRows+'</div>' +
      '</div>';
  }}).join('');

  // Clear highlight after render
  if(highlightedLang) setTimeout(() => {{ highlightedLang = null; }}, 2000);
}}

function renderCategoryChips() {{
  const chips = document.getElementById('category-chips');
  const appMap = buildAppMap();
  const allApps = Object.values(appMap);
  const cats = {{}};
  allApps.forEach(a => {{ if(a.category) cats[a.category] = (cats[a.category]||0) + 1; }});
  const sorted = Object.entries(cats).sort((a,b) => b[1] - a[1]);
  if(sorted.length === 0) {{ chips.innerHTML = ''; return; }}
  const catClass = c => 'cat-' + c.toLowerCase().replace(/\\s+/g, '-');
  chips.innerHTML =
    '<span class="chip'+(activeCategoryFilter===null?' active':'')+'" data-cat="all">All</span>' +
    sorted.map(([cat, count]) =>
      '<span class="chip'+(activeCategoryFilter===cat?' active':'')+'" data-cat="'+cat+'">' +
      '<span class="category-badge '+catClass(cat)+'">'+cat+'</span>' +
      ' <span class="chip-count">'+count+'</span></span>'
    ).join('');
  chips.querySelectorAll('.chip').forEach(chip => {{
    chip.addEventListener('click', () => {{
      const c = chip.dataset.cat;
      activeCategoryFilter = c === 'all' ? null : c;
      renderCategoryChips();
      renderApps(document.getElementById('search').value);
    }});
  }});
}}

function renderApps(filter) {{
  const grid = document.getElementById('app-grid');
  const fl = (filter||'').toLowerCase();
  const appMap = buildAppMap();

  let apps = Object.values(appMap);
  if(fl) apps = apps.filter(a => a.name.toLowerCase().includes(fl) ||
    a.trackers.some(t => t.title.toLowerCase().includes(fl)));
  if(activeEntityFilter) apps = apps.filter(a =>
    activeEntityFilter === 'r' ? a.isRelay :
    activeEntityFilter === 's' ? a.isSdk :
    !a.isRelay && !a.isSdk);
  if(activeCategoryFilter) apps = apps.filter(a => a.category === activeCategoryFilter);
  if(activePlatformFilter) apps = apps.filter(a => (a.platforms||[]).includes(activePlatformFilter));

  if(appSort === 'trackers') apps.sort((a,b) => b.trackers.length - a.trackers.length);
  else if(appSort === 'stars') apps.sort((a,b) => (b.stars||0) - (a.stars||0));
  else if(appSort === 'yes') apps.sort((a,b) =>
    b.trackers.reduce((s,t) => s+t.cells.filter(c=>c==='y').length,0) -
    a.trackers.reduce((s,t) => s+t.cells.filter(c=>c==='y').length,0));
  else if(appSort === 'alpha') apps.sort((a,b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));

  if(!apps.length) {{ grid.innerHTML = '<div class="empty-state">No apps match your search</div>'; return; }}

  grid.innerHTML = apps.slice(0,100).map(a => {{
    const totalY = a.trackers.reduce((s,t) => s+t.cells.filter(c=>c==='y').length, 0);
    const totalN = a.trackers.reduce((s,t) => s+t.cells.filter(c=>c==='n').length, 0);
    const totalQ = a.trackers.reduce((s,t) => s+t.cells.filter(c=>c==='?').length, 0);
    const entityBadge = a.isRelay ? ' <span class="entity-badge relay">relay</span>'
                      : a.isSdk ? ' <span class="entity-badge sdk">sdk</span>' : '';
    const starsHtml = a.stars > 0 ? '<span class="app-stars">\\u2B50 '+fmtStars(a.stars)+'</span>' : '';
    const langHtml = a.lang ? '<span class="lang-badge" style="cursor:pointer" onclick="event.stopPropagation();switchToTab(\\x27languages\\x27);setLangEntityFilter(null);highlightLang(\\x27'+esc(a.lang)+'\\x27)">'+esc(a.lang)+'</span>' : '';
    const platHtml = (a.platforms||[]).map(p => '<span class="platform-badge">'+esc(p)+'</span>').join('');
    const catCls = a.category ? 'cat-' + a.category.toLowerCase().replace(/\\s+/g, '-') : '';
    const catHtml = a.category ? ' <span class="category-badge '+catCls+'">'+esc(a.category)+'</span>' : '';
    const repoHtml = a.url ? '<a class="app-repo" href="'+esc(a.url)+'" target="_blank" rel="noopener" onclick="event.stopPropagation()">'+esc(a.url.replace(/^https?:\\/\\//,'').replace(/\\/$/,''))+'</a>' : '';

    const rows = a.trackers.slice(0,8).map(t => {{
      const dots = t.cells.slice(0,8).map(c =>
        '<div class="dot dot-'+(c==='y'?'y':c==='n'?'n':c==='?'?'q':c==='p'?'p':'e')+'"></div>'
      ).join('');
      return '<div class="app-tracker-row"><span class="tracker-name">#'+t.n+' '+esc(t.title)+'</span>' +
        '<span class="tracker-dots">'+dots+'</span></div>';
    }}).join('');

    return '<div class="app-card" data-app="'+esc(a.name)+'">' +
      '<div class="app-name">'+esc(a.name)+entityBadge+starsHtml+langHtml+platHtml+catHtml+'</div>' +
      (repoHtml ? '<div style="margin-bottom:0.3rem">'+repoHtml+'</div>' : '') +
      '<div class="app-meta">'+a.trackers.length+' trackers \\u00b7 '+
      '<span style="color:var(--green)">'+totalY+'\\u2705</span> '+
      '<span style="color:var(--red)">'+totalN+'\\u274c</span> '+
      '<span style="color:var(--yellow)">'+totalQ+'?</span></div>' +
      '<div class="app-trackers">'+rows+'</div>' +
      (a.trackers.length > 8 ? '<div style="color:var(--text2);font-size:0.75rem;margin-top:0.3rem">+'+(a.trackers.length-8)+' more...</div>' : '') +
      '</div>';
  }}).join('');
}}

// Sort buttons
document.querySelectorAll('.sort-btn').forEach(btn => {{
  btn.addEventListener('click', () => {{
    document.querySelectorAll('.sort-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    appSort = btn.dataset.sort;
    renderApps(document.getElementById('search').value);
  }});
}});

// App card click delegation (handles app-grid and cross-tab results)
document.querySelector('.container').addEventListener('click', e => {{
  const card = e.target.closest('.app-card');
  if(card && card.dataset.app) openAppDetail(card.dataset.app);
}});

// ── Issue Rendering ──
let activeCategory = null;
function renderIssueChips() {{
  const chips = document.getElementById('issue-chips');
  const cats = Object.entries(CAT_COUNTS).filter(([c]) => c !== 'Meta').sort((a,b) => b[1]-a[1]);
  chips.innerHTML = '<span class="chip'+(activeCategory===null?' active':'')+'" data-cat="all">All <span class="chip-count">'+ISSUES.filter(i=>i.cat!=='Meta').length+'</span></span>' +
    cats.map(([cat, count]) =>
      '<span class="chip'+(activeCategory===cat?' active':'')+'" data-cat="'+esc(cat)+'">'+esc(cat)+' <span class="chip-count">'+count+'</span></span>'
    ).join('');

  chips.querySelectorAll('.chip').forEach(chip => {{
    chip.addEventListener('click', () => {{
      const cat = chip.dataset.cat;
      activeCategory = cat === 'all' ? null : cat;
      renderIssueChips();
      renderIssues(document.getElementById('search').value);
    }});
  }});
}}

function renderIssues(filter) {{
  const grid = document.getElementById('issue-grid');
  const fl = (filter||'').toLowerCase();
  let filtered = ISSUES.filter(i => i.cat !== 'Meta');

  if(activeCategory) filtered = filtered.filter(i => i.cat === activeCategory);
  if(fl) filtered = filtered.filter(i =>
    i.t.toLowerCase().includes(fl) ||
    i.labels.some(l => l.toLowerCase().includes(fl)) ||
    String(i.n).includes(fl)
  );

  if(!filtered.length) {{ grid.innerHTML = '<div class="empty-state">No issues match your filter</div>'; return; }}

  grid.innerHTML = filtered.slice(0, 200).map(i => {{
    const tags = i.labels.slice(0,6).map(l => {{
      if(l.startsWith('nip-')||l.startsWith('nip ')) return labelTag(l);
      if(l.startsWith('kind')) return labelTag(l);
      let cls = 'label-tag';
      if(l === i.cat.toLowerCase() || l === 'positive-interop') cls += ' cat';
      return '<span class="'+cls+'">'+esc(l)+'</span>';
    }}).join('');
    return '<a class="issue-card" href="'+ISSUE_BASE+i.n+'" target="_blank" rel="noopener">' +
      '<div class="issue-title">'+esc(i.t)+'</div>' +
      '<div class="issue-meta">' +
      '<span class="label-tag cat">'+esc(i.cat)+'</span>' +
      tags +
      '<span class="issue-num">#'+i.n+'</span>' +
      '</div></a>';
  }}).join('');
}}

// ── Matrix Rendering ──
let matrixVisibleCols = null; // null = all visible; Set of issue numbers when filtered
let matrixFilterMode = 'nip'; // 'nip' or 'kind'

function buildMatrixFilters() {{
  const filtersEl = document.getElementById('matrix-filters');
  const toggleEl = document.getElementById('matrix-mode-toggle');

  // Render mode toggle
  toggleEl.innerHTML = 'Filter by: ' +
    '<span class="sort-btn'+(matrixFilterMode==='nip'?' active':'')+'" data-matrix-mode="nip">NIP</span>' +
    '<span class="sort-btn'+(matrixFilterMode==='kind'?' active':'')+'" data-matrix-mode="kind">Kind</span>';
  toggleEl.querySelectorAll('.sort-btn').forEach(btn => {{
    btn.addEventListener('click', () => {{
      const mode = btn.dataset.matrixMode;
      if(mode === matrixFilterMode) return;
      matrixFilterMode = mode;
      matrixVisibleCols = null; // reset filter state on mode switch
      buildMatrixFilters();
      applyMatrixFilter();
    }});
  }});

  // Build label -> issue mapping based on mode
  const labelMap = {{}};  // key -> {{ label, issues }}
  function addLabel(key, label, issueNum) {{
    if(!labelMap[key]) labelMap[key] = {{ label: label, issues: [] }};
    if(!labelMap[key].issues.includes(issueNum)) labelMap[key].issues.push(issueNum);
  }}

  DATA.forEach(t => {{
    (t.l || []).forEach(l => {{
      const low = l.toLowerCase();
      if(matrixFilterMode === 'nip') {{
        if(low.startsWith('nip-') || low.startsWith('nip ')) {{
          addLabel(low.replace(/\\s+/g, '-'), l, t.n);
        }}
      }} else {{
        if(low.startsWith('kind')) {{
          addLabel(low, l, t.n);
        }}
      }}
    }});
    if(matrixFilterMode === 'nip') {{
      const titleMatches = t.t.match(/\\bnip[-\\s](\\d+[a-z0-9]*)\\b/gi) || [];
      titleMatches.forEach(m => {{
        const key = m.toLowerCase().replace(/\\s+/g, '-');
        addLabel(key, key, t.n);
      }});
    }} else {{
      const kindMatches = t.t.match(/\\bkind\\s*(\\d+)\\b/gi) || [];
      kindMatches.forEach(m => {{
        const key = m.toLowerCase().replace(/\\s+/g, ' ');
        addLabel(key, key, t.n);
      }});
    }}
  }});

  const entries = Object.entries(labelMap).sort((a,b) => {{
    const na = parseInt(a[0].replace(/\\D/g,''))||999;
    const nb = parseInt(b[0].replace(/\\D/g,''))||999;
    return na - nb;
  }});

  const filterLabel = matrixFilterMode === 'nip' ? 'Filter columns by NIP' : 'Filter columns by Kind';
  let html = '<div class="filter-section">';
  html += '<span class="filter-label">'+filterLabel+'</span>';
  html += '<div class="filter-chips">';
  html += '<span class="chip active" data-mfilter="all">All <span class="chip-count">'+DATA.length+'</span></span>';
  html += '<span class="chip" data-mfilter="clear">None</span>';
  if(matrixFilterMode === 'nip') {{
    const rnIssues = DATA.filter(t => t.rn).map(t => t.n);
    if(rnIssues.length > 0) {{
      html += '<span class="chip" data-mfilter="item" data-issues="'+rnIssues.join(',')+'" style="border-color:#00bcd4;color:#00bcd4">Relay NIPs <span class="chip-count">'+rnIssues.length+'</span></span>';
    }}
  }}
  entries.forEach(([key, val]) => {{
    html += '<span class="chip" data-mfilter="item" data-issues="'+val.issues.join(',')+'">'+esc(val.label)+' <span class="chip-count">'+val.issues.length+'</span></span>';
  }});
  // Add "unlabeled/other" chip
  const labeledIssues = new Set();
  entries.forEach(([k,v]) => v.issues.forEach(n => labeledIssues.add(n)));
  const unlabeled = DATA.filter(t => !labeledIssues.has(t.n));
  if(unlabeled.length) {{
    html += '<span class="chip" data-mfilter="item" data-issues="'+unlabeled.map(t=>t.n).join(',')+'">Other <span class="chip-count">'+unlabeled.length+'</span></span>';
  }}
  html += '</div></div>';

  filtersEl.innerHTML = html;

  // Click handlers
  filtersEl.querySelectorAll('.chip').forEach(chip => {{
    chip.addEventListener('click', () => {{
      const mode = chip.dataset.mfilter;
      if(mode === 'all') {{
        matrixVisibleCols = null;
        filtersEl.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
        chip.classList.add('active');
      }} else if(mode === 'clear') {{
        matrixVisibleCols = new Set();
        filtersEl.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
        chip.classList.add('active');
      }} else if(mode === 'item') {{
        const issueNums = chip.dataset.issues.split(',').map(Number);
        const allChip = filtersEl.querySelector('[data-mfilter="all"]');
        const clearChip = filtersEl.querySelector('[data-mfilter="clear"]');

        if(matrixVisibleCols === null) {{
          matrixVisibleCols = new Set(issueNums);
          allChip.classList.remove('active');
          clearChip.classList.remove('active');
          chip.classList.add('active');
        }} else {{
          if(chip.classList.contains('active')) {{
            issueNums.forEach(n => matrixVisibleCols.delete(n));
            chip.classList.remove('active');
          }} else {{
            issueNums.forEach(n => matrixVisibleCols.add(n));
            chip.classList.add('active');
          }}
          allChip.classList.remove('active');
          clearChip.classList.remove('active');
          if(matrixVisibleCols.size >= DATA.length) {{
            matrixVisibleCols = null;
            allChip.classList.add('active');
            filtersEl.querySelectorAll('[data-mfilter="item"]').forEach(c => c.classList.remove('active'));
          }}
          if(matrixVisibleCols && matrixVisibleCols.size === 0) {{
            clearChip.classList.add('active');
          }}
        }}
      }}
      applyMatrixFilter();
    }});
  }});
}}

function applyMatrixFilter() {{
  const container = document.getElementById('matrix-container');
  DATA.forEach((t, idx) => {{
    const colIdx = idx + 1; // +1 for app name column
    const visible = matrixVisibleCols === null || matrixVisibleCols.has(t.n);
    // Toggle header
    const th = container.querySelector('th[data-col="'+colIdx+'"]');
    if(th) th.classList.toggle('matrix-col-hidden', !visible);
    // Toggle data cells
    container.querySelectorAll('td[data-col="'+colIdx+'"]').forEach(td => {{
      td.classList.toggle('matrix-col-hidden', !visible);
    }});
  }});
}}

function renderMatrix() {{
  const container = document.getElementById('matrix-container');
  const appCount = {{}};
  DATA.forEach(t => t.r.forEach(r => {{
    const k = r.a.toLowerCase();
    appCount[k] = (appCount[k]||0) + 1;
  }}));
  const topApps = Object.entries(appCount).sort((a,b)=>b[1]-a[1]).slice(0,30).map(e=>e[0]);

  let html = '<table class="matrix-table"><thead><tr><th class="app-header">App</th>';
  DATA.forEach((t, idx) => {{
    const short = esc(t.t.replace(/positive interoperability( tracker)?/gi,'')
      .replace(/tracker/gi,'').trim());
    const rnCls = t.rn ? ' relay-nip' : '';
    const rnDot = t.rn ? '<span class="relay-nip-dot" title="Relay-tagged NIP"></span>' : '';
    html += '<th class="rotated'+rnCls+'" data-col="'+(idx+1)+'" title="'+esc(t.t)+(t.rn?' (relay NIP)':'')+'">'+short+rnDot+'</th>';
  }});
  html += '</tr></thead><tbody>';

  // Separate clients and relays
  const clientApps = topApps.filter(k => !relaySet.has(k));
  const relayApps = topApps.filter(k => relaySet.has(k));

  function renderMatrixRows(appKeys) {{
    appKeys.forEach(appKey => {{
      let displayName = appKey;
      for(const t of DATA) {{
        for(const r of t.r) {{
          if(r.a.toLowerCase() === appKey) {{ displayName = r.a; break; }}
        }}
        if(displayName !== appKey) break;
      }}

      html += '<tr><td class="app-cell">'+esc(displayName)+'</td>';
      DATA.forEach((t, idx) => {{
        const row = t.r.find(r => r.a.toLowerCase() === appKey);
        if(!row) {{ html += '<td data-col="'+(idx+1)+'"></td>'; return; }}
        const INFO_COLS = ['caching','comment','...'];
        const entries = Object.entries(row.c).filter(([k])=>!INFO_COLS.includes(k.toLowerCase().trim()));
        const vals = entries.map(([,v])=>v);
        const y = vals.filter(v=>v==='y').length;
        const n = vals.filter(v=>v==='n').length;
        const q = vals.filter(v=>v==='?').length;
        const tip = esc(displayName)+' \\u00d7 '+esc(t.t.replace(/positive interoperability( tracker)?/gi,'').replace(/tracker/gi,'').trim())+': '+y+'\\u2705 '+n+'\\u274c '+q+'?';
        if(y > 0 && n === 0 && q === 0) html += '<td class="m-y" title="'+tip+'" data-col="'+(idx+1)+'" data-issue="'+t.n+'">\\u2705</td>';
        else if(n > 0 && y === 0) html += '<td class="m-n" title="'+tip+'" data-col="'+(idx+1)+'" data-issue="'+t.n+'">\\u274c</td>';
        else if(q > 0 && y === 0 && n === 0) html += '<td class="m-q" title="'+tip+'" data-col="'+(idx+1)+'" data-issue="'+t.n+'">?</td>';
        else if(y > 0) html += '<td class="m-p" title="'+tip+'" data-col="'+(idx+1)+'" data-issue="'+t.n+'">\\u25d0</td>';
        else html += '<td data-col="'+(idx+1)+'"></td>';
      }});
      html += '</tr>';
    }});
  }}

  renderMatrixRows(clientApps);

  // Add relay divider and rows if any
  if(relayApps.length > 0) {{
    html += '<tr class="type-divider"><td colspan="'+(DATA.length+1)+'">Relays</td></tr>';
    renderMatrixRows(relayApps);
  }}

  html += '</tbody></table>';
  container.innerHTML = html;

  // Matrix cell click handler
  container.querySelectorAll('td[data-issue]').forEach(td => {{
    td.addEventListener('click', () => window.open(ISSUE_BASE + td.dataset.issue));
  }});

  // Build filter chips
  buildMatrixFilters();
}}

// ── Detail Overlays ──
function openDetail(num) {{
  const t = DATA.find(d => d.n === num);
  if(!t) return;
  document.getElementById('detail-title').textContent = '#' + t.n + ' ' + t.t;
  document.getElementById('detail-repo-link').style.display = 'none';
  document.getElementById('detail-link').href = ISSUE_BASE + t.n;
  document.getElementById('detail-link').textContent = 'View on GitHub \\u2192';

  const schemaLink = document.getElementById('detail-schema-link');
  const specLabel = (t.l || []).find(l => /^(nip|mip)-\\d/i.test(l));
  if(specLabel) {{
    const dir = specLabel.toLowerCase().replace(/\\s+/g, '-');
    const prefix = dir.startsWith('mip-') ? 'mips' : 'nips';
    const schemataPath = prefix + '/' + dir;
    if(SCHEMATA_NIPS.has(schemataPath)) {{
      schemaLink.href = SCHEMATA_URL + '/tree/master/' + schemataPath;
      schemaLink.style.display = '';
    }} else {{
      schemaLink.style.display = 'none';
    }}
  }} else {{
    schemaLink.style.display = 'none';
  }}

  const clients = t.r.filter(r => r.tp === 'c');
  const sdks = t.r.filter(r => r.tp === 's');
  const relays = t.r.filter(r => r.tp === 'r');
  const infoCols = ['caching','comment','comments','notes','note'];
  const visibleH = t.h.filter(h => !infoCols.includes(h.toLowerCase().trim()));
  const colSpan = visibleH.length + 1;

  let html = '<thead><tr><th>App</th>';
  visibleH.forEach(h => html += '<th>'+esc(h)+'</th>');
  html += '</tr></thead><tbody>';

  function renderDetailRows(rows) {{
    rows.forEach(r => {{
      const rBadge = r.tp === 'r' ? ' <span class="entity-badge relay">relay</span>'
                   : r.tp === 's' ? ' <span class="entity-badge sdk">sdk</span>' : '';
      html += '<tr><td><strong>'+esc(r.a)+'</strong>'+rBadge+'</td>';
      visibleH.forEach(h => {{
        const v = r.c[h] || '';
        if(v==='y') html += '<td class="cell-y">\\u2705</td>';
        else if(v==='n') html += '<td class="cell-n">\\u274c</td>';
        else if(v==='?') html += '<td class="cell-q">?</td>';
        else if(v==='p') html += '<td class="cell-p">\\u25d0</td>';
        else html += '<td></td>';
      }});
      html += '</tr>';
    }});
  }}

  renderDetailRows(clients);
  if(sdks.length > 0) {{
    html += '<tr class="type-divider"><td colspan="'+colSpan+'" style="color:#f0883e;border-top-color:#f0883e;background:rgba(240,136,62,0.08)">SDKs / Libraries</td></tr>';
    renderDetailRows(sdks);
  }}
  if(relays.length > 0) {{
    html += '<tr class="type-divider"><td colspan="'+colSpan+'">Relays</td></tr>';
    renderDetailRows(relays);
  }}
  html += '</tbody>';
  document.getElementById('detail-table').innerHTML = html;
  document.getElementById('detail-overlay').classList.add('open');
}}

function openAppDetail(name) {{
  const appMap = buildAppMap();
  const key = name.toLowerCase();
  const app = appMap[key];
  if(!app) return;

  const appTypeSuffix = app.isRelay ? ' (Relay)' : app.isSdk ? ' (SDK)' : '';
  const starsSuffix = app.stars > 0 ? ' \\u2B50 ' + fmtStars(app.stars) : '';
  document.getElementById('detail-title').textContent = app.name + appTypeSuffix + starsSuffix + ' — Tracker Details';
  const repoLinkEl = document.getElementById('detail-repo-link');
  if(app.url) {{
    repoLinkEl.href = app.url;
    repoLinkEl.textContent = '\\u2197 ' + app.url.replace(/^https?:\\/\\//,'').replace(/\\/$/,'');
    repoLinkEl.style.display = '';
  }} else {{
    repoLinkEl.style.display = 'none';
  }}
  document.getElementById('detail-link').href = ISSUE_BASE;
  document.getElementById('detail-link').textContent = 'Browse all issues \\u2192';
  document.getElementById('detail-schema-link').style.display = 'none';

  let html = '<thead><tr><th>Tracker</th><th>Status</th></tr></thead><tbody>';
  app.trackers.forEach(t => {{
    const y = t.cells.filter(c=>c==='y').length;
    const n = t.cells.filter(c=>c==='n').length;
    const q = t.cells.filter(c=>c==='?').length;
    let status = '';
    if(y > 0 && n === 0 && q === 0) status = '<span class="cell-y">\\u2705 Full support</span>';
    else if(n > 0 && y === 0) status = '<span class="cell-n">\\u274c Not supported</span>';
    else if(y > 0 && n > 0) status = '<span class="cell-p">\\u25d0 Partial</span>';
    else if(q > 0) status = '<span class="cell-q">? Unknown</span>';
    else status = '<span style="color:var(--text2)">\\u2014</span>';
    html += '<tr><td><a href="'+ISSUE_BASE+t.n+'" target="_blank" style="color:var(--accent);text-decoration:none">#'+t.n+' '+esc(t.title)+'</a></td><td>'+status+'</td></tr>';
  }});
  html += '</tbody>';
  document.getElementById('detail-table').innerHTML = html;
  document.getElementById('detail-overlay').classList.add('open');
}}

function closeDetail() {{
  document.getElementById('detail-overlay').classList.remove('open');
  document.getElementById('detail-link').textContent = 'View on GitHub \\u2192';
  document.getElementById('detail-schema-link').style.display = 'none';
}}

document.getElementById('detail-overlay').addEventListener('click', e => {{
  if(e.target.id === 'detail-overlay') closeDetail();
}});

// ── NIP Overlay ──
function openNipOverlay() {{
  const list = document.getElementById('nip-list');
  const sorted = [...nipSet].sort((a,b) => {{
    const na = parseInt(a.replace(/\\D/g,''))||999;
    const nb = parseInt(b.replace(/\\D/g,''))||999;
    return na - nb;
  }});
  // Count how many trackers reference each NIP
  const nipTrackerCount = {{}};
  sorted.forEach(nip => {{ nipTrackerCount[nip] = 0; }});
  DATA.forEach(t => {{
    const tNips = new Set();
    (t.l||[]).forEach(l => {{
      const low = l.toLowerCase().replace(/\\s+/g,'-');
      if(low.startsWith('nip-')) tNips.add(low);
    }});
    tNips.forEach(n => {{ if(nipTrackerCount[n] !== undefined) nipTrackerCount[n]++; }});
  }});
  list.innerHTML = sorted.map(nip => {{
    const num = parseInt(nip.replace(/\\D/g,''))||0;
    const url = 'https://github.com/nostr-protocol/nips/blob/master/'+String(num).padStart(2,'0')+'.md';
    const count = nipTrackerCount[nip] || 0;
    const countBadge = count > 0 ? ' <span style="color:var(--text2);font-size:0.75rem">('+count+' trackers)</span>' : '';
    const rnTag = RELAY_NIPS.has(num) ? ' <span class="relay-nip-badge">relay</span>' : '';
    return '<div style="margin-bottom:0.5rem;break-inside:avoid"><a href="'+url+'" target="_blank" rel="noopener" style="color:var(--accent);text-decoration:none;font-weight:600">NIP-'+num+'</a>'+rnTag+countBadge+'</div>';
  }}).join('');
  document.getElementById('nip-overlay').classList.add('open');
}}
function closeNipOverlay() {{
  document.getElementById('nip-overlay').classList.remove('open');
}}
document.getElementById('nip-overlay').addEventListener('click', e => {{
  if(e.target.id === 'nip-overlay') closeNipOverlay();
}});

// ── Cross-tab search ──
function getActiveTab() {{
  const active = document.querySelector('.tab.active');
  return active ? active.dataset.tab : 'trackers';
}}

function filterTrackers(fl) {{
  if(!fl) return DATA;
  return DATA.filter(t =>
    t.t.toLowerCase().includes(fl) || t.l.some(l => l.toLowerCase().includes(fl))
    || t.r.some(r => r.a.toLowerCase().includes(fl)));
}}

function filterIssues(fl) {{
  let filtered = ISSUES.filter(i => i.cat !== 'Meta');
  if(activeCategory) filtered = filtered.filter(i => i.cat === activeCategory);
  if(!fl) return filtered;
  return filtered.filter(i =>
    i.t.toLowerCase().includes(fl) ||
    i.labels.some(l => l.toLowerCase().includes(fl)) ||
    String(i.n).includes(fl));
}}

function filterApps(fl) {{
  const appMap = buildAppMap();
  let apps = Object.values(appMap);
  if(!fl) return apps;
  return apps.filter(a => a.name.toLowerCase().includes(fl) ||
    a.trackers.some(t => t.title.toLowerCase().includes(fl)));
}}

function renderCrossTabResults(searchVal) {{
  const fl = (searchVal || '').toLowerCase();
  const tab = getActiveTab();

  // Clear all cross-tab sections
  ['cross-trackers', 'cross-apps', 'cross-issues'].forEach(id => {{
    const el = document.getElementById(id);
    if(el) el.innerHTML = '';
  }});

  if(!fl) return;

  const crossEl = document.getElementById('cross-' + tab);
  if(!crossEl) return;

  let html = '';
  const otherTabs = ['trackers', 'apps', 'issues'].filter(t => t !== tab);

  otherTabs.forEach(otherTab => {{
    let count = 0;
    let sectionHtml = '';

    if(otherTab === 'trackers') {{
      const matches = filterTrackers(fl);
      count = matches.length;
      if(count === 0) return;
      sectionHtml = '<div class="tracker-grid">' + matches.slice(0, 6).map(t => {{
        let y=0,n=0,q=0,p=0;
        t.r.forEach(r => Object.values(r.c).forEach(v => {{
          if(v==='y') y++; else if(v==='n') n++; else if(v==='?') q++; else if(v==='p') p++;
        }}));
        const total = y+n+q+p || 1;
        const labels = prioritizeLabels(t.l, 5).map(l => labelTag(l)).join('');
        const title = esc(t.t.replace(/positive interoperability( tracker)?/gi,'').replace(/tracker/gi,'').trim());
        const xnC = t.r.filter(r => r.tp === 'c').length;
        const xnS = t.r.filter(r => r.tp === 's').length;
        const xnR = t.r.filter(r => r.tp === 'r').length;
        let xCountParts = [];
        if(xnC > 0) xCountParts.push(xnC + ' apps');
        if(xnS > 0) xCountParts.push(xnS + ' SDKs');
        if(xnR > 0) xCountParts.push(xnR + ' relays');
        const xCountLabel = xCountParts.join(', ') || t.r.length + ' entries';
        const xRnBadge = t.rn ? '<span class="relay-nip-badge">relay NIP</span>' : '';
        return '<div class="tracker-card" onclick="openDetail('+t.n+')">' +
          '<div class="card-header"><span class="card-title">'+title+xRnBadge+'</span>' +
          '<span class="card-num">#'+t.n+' \\u00b7 '+xCountLabel+'</span></div>' +
          '<div class="card-labels">'+labels+'</div>' +
          '<div class="bar-container">' +
          '<div class="bar-yes" style="width:'+(y/total*100)+'%"></div>' +
          '<div class="bar-no" style="width:'+(n/total*100)+'%"></div>' +
          '<div class="bar-unk" style="width:'+(q/total*100)+'%"></div>' +
          '<div class="bar-other" style="width:'+(p/total*100)+'%"></div>' +
          '</div>' +
          '<div class="bar-stats"><span class="g">'+y+' \\u2705</span><span class="r">'+n+' \\u274c</span><span class="y">'+q+' ?</span></div>' +
          '</div>';
      }}).join('') + '</div>';
    }} else if(otherTab === 'issues') {{
      const matches = filterIssues(fl);
      count = matches.length;
      if(count === 0) return;
      sectionHtml = '<div class="issue-grid">' + matches.slice(0, 6).map(i => {{
        const tags = i.labels.slice(0,6).map(l => labelTag(l)).join('');
        return '<a class="issue-card" href="'+ISSUE_BASE+i.n+'" target="_blank" rel="noopener">' +
          '<div class="issue-title">'+esc(i.t)+'</div>' +
          '<div class="issue-meta">' +
          '<span class="label-tag cat">'+esc(i.cat)+'</span>' +
          tags +
          '<span class="issue-num">#'+i.n+'</span>' +
          '</div></a>';
      }}).join('') + '</div>';
    }} else if(otherTab === 'apps') {{
      const matches = filterApps(fl);
      count = matches.length;
      if(count === 0) return;
      sectionHtml = '<div class="app-grid">' + matches.slice(0, 6).map(a => {{
        const totalY = a.trackers.reduce((s,t) => s+t.cells.filter(c=>c==='y').length, 0);
        const totalN = a.trackers.reduce((s,t) => s+t.cells.filter(c=>c==='n').length, 0);
        const rBdg = a.isRelay ? ' <span class="entity-badge relay">relay</span>'
                   : a.isSdk ? ' <span class="entity-badge sdk">sdk</span>' : '';
        return '<div class="app-card" data-app="'+esc(a.name)+'">' +
          '<div class="app-name">'+esc(a.name)+rBdg+'</div>' +
          '<div class="app-meta">'+a.trackers.length+' trackers \\u00b7 '+
          '<span style="color:var(--green)">'+totalY+'\\u2705</span> '+
          '<span style="color:var(--red)">'+totalN+'\\u274c</span></div>' +
          '</div>';
      }}).join('') + '</div>';
    }}

    const tabLabel = otherTab.charAt(0).toUpperCase() + otherTab.slice(1);
    html += '<div class="cross-tab-section">' +
      '<div class="cross-tab-header" onclick="switchToTab(\\x27'+otherTab+'\\x27)">' +
      'Also in '+tabLabel+' <span class="cross-tab-count">'+count+'</span> \\u2192</div>' +
      sectionHtml + '</div>';
  }});

  crossEl.innerHTML = html;
}}

function switchToTab(tab) {{
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelector('.tab[data-tab="'+tab+'"]').classList.add('active');
  document.getElementById('p-'+tab).classList.add('active');
  const val = document.getElementById('search').value;
  renderCrossTabResults(val);
}}

function setEntityFilter(type) {{
  activeEntityFilter = type;
  renderEntityChips();
  renderApps(document.getElementById('search').value);
}}

function setLanguageFilter(lang) {{
  switchToTab('languages');
  setLangEntityFilter(null);
  highlightLang(lang);
}}

function setAppSort(sort) {{
  appSort = sort;
  document.querySelectorAll('.sort-btn').forEach(b => {{
    b.classList.toggle('active', b.dataset.sort === sort);
  }});
  renderApps(document.getElementById('search').value);
}}

// ── Search ──
let searchTimeout;
document.getElementById('search').addEventListener('input', e => {{
  clearTimeout(searchTimeout);
  searchTimeout = setTimeout(() => {{
    const val = e.target.value;
    renderTrackers(val);
    renderApps(val);
    renderIssues(val);
    renderCrossTabResults(val);
  }}, 200);
}});

// ── Keyboard ──
document.addEventListener('keydown', e => {{
  if(e.key === 'Escape') {{ closeDetail(); closeNipOverlay(); }}
}});

// ── Review Queue (side drawer) ──
function renderReviewQueue() {{
  const fab = document.getElementById('review-fab');
  const badge = document.getElementById('fab-badge');
  const body = document.getElementById('review-drawer-body');
  const activeQueue = REVIEW_QUEUE.filter(r => !r.resolved);
  if(!activeQueue.length) return;
  fab.classList.remove('hidden');
  badge.textContent = activeQueue.length;
  body.innerHTML = activeQueue.map(r =>
    '<div class="review-item">' +
    '<div class="ri-top"><a class="ri-issue" href="'+ISSUE_BASE+r.issue+'" target="_blank">#'+r.issue+'</a>' +
    '<span class="ri-app">'+esc(r.app)+'</span></div>' +
    '<div class="ri-evidence">'+esc(r.evidence)+'</div>' +
    '<div class="ri-action">'+esc(r.action)+'</div>' +
    '</div>'
  ).join('');
}}
function openReviewDrawer() {{
  document.getElementById('review-drawer').classList.add('open');
  document.getElementById('review-scrim').classList.add('open');
}}
function closeReviewDrawer() {{
  document.getElementById('review-drawer').classList.remove('open');
  document.getElementById('review-scrim').classList.remove('open');
}}

// ── NIP label click delegation ──
document.addEventListener('click', function(e) {{
  var el = e.target.closest('[data-nip-filter]');
  if (!el) return;
  e.stopPropagation();
  var nip = el.getAttribute('data-nip-filter');
  document.getElementById('search').value = nip;
  renderTrackers(nip);
  renderApps(nip);
  renderIssues(nip);
  renderCrossTabResults(nip);
  switchToTab('trackers');
}});

// ── Freshness pill ──
(function() {{
  const pill = document.getElementById('freshness-pill');
  if(!pill) return;
  const iso = pill.dataset.iso;
  if(!iso) return;
  const diff = Date.now() - new Date(iso).getTime();
  const hrs = diff / 3600000;
  pill.textContent = 'Updated ' + timeAgo(iso);
  if(hrs < 24) pill.classList.add('freshness-green');
  else if(hrs < 168) pill.classList.add('freshness-yellow');
  else pill.classList.add('freshness-red');
}})();

// ── Init ──
renderReviewQueue();
renderTrackers();
renderEntityChips();
renderCategoryChips();
renderPlatformChips();
renderApps();
renderIssueChips();
renderIssues();
renderMatrix();

// ── Stars Chart ──
let starsChartRendered = false;
function renderStarsChart() {{
  if(starsChartRendered) return;
  starsChartRendered = true;
  const appMap = buildAppMap();
  const entries = Object.values(appMap)
    .filter(a => a.stars > 0)
    .sort((a,b) => b.stars - a.stars);
  if(!entries.length) {{
    document.getElementById('stars-chart').parentElement.innerHTML =
      '<div class="empty-state">No GitHub star data available</div>';
    return;
  }}
  const labels = entries.map(a => a.name);
  const data = entries.map(a => a.stars);
  const colors = entries.map(a => a.isRelay ? 'rgba(0,188,212,0.7)' : 'rgba(88,166,255,0.7)');
  const borderColors = entries.map(a => a.isRelay ? '#00bcd4' : '#58a6ff');

  const wrap = document.getElementById('stars-chart-wrap');
  wrap.style.height = '500px';

  const script = document.createElement('script');
  script.src = 'https://cdn.jsdelivr.net/npm/chart.js@4.4.7/dist/chart.umd.min.js';
  script.onload = function() {{
    const ctx = document.getElementById('stars-chart').getContext('2d');
    new Chart(ctx, {{
      type: 'bar',
      data: {{
        labels: labels,
        datasets: [{{
          label: 'GitHub Stars',
          data: data,
          backgroundColor: colors,
          borderColor: borderColors,
          borderWidth: 1
        }}]
      }},
      options: {{
        responsive: true,
        maintainAspectRatio: false,
        plugins: {{
          legend: {{ display: false }},
          tooltip: {{
            titleFont: {{ size: 16, weight: 'bold' }},
            bodyFont: {{ size: 15 }},
            padding: 12,
            displayColors: false,
            callbacks: {{
              title: function(items) {{ return items[0].label; }},
              label: function(ctx) {{ return ctx.raw.toLocaleString() + ' ★'; }}
            }}
          }}
        }},
        categoryPercentage: 0.95,
        barPercentage: 0.95,
        scales: {{
          y: {{
            type: 'logarithmic',
            title: {{ display: true, text: 'Stars (log scale)', color: '#8b949e' }},
            grid: {{ color: 'rgba(48,54,61,0.5)' }},
            ticks: {{
              color: '#8b949e',
              callback: function(val) {{
                const log = Math.log10(val);
                if(Math.abs(log - Math.round(log)) < 0.001) return val.toLocaleString();
                return '';
              }}
            }},
            min: 1
          }},
          x: {{
            grid: {{ display: false }},
            ticks: {{ display: false }}
          }}
        }}
      }}
    }});

    // Summary stats
    const total = data.reduce((s,v) => s+v, 0);
    const median = data[Math.floor(data.length/2)];
    const top5 = entries.slice(0,5).map(a => a.name + ' (' + fmtStars(a.stars) + ')').join(', ');
    document.getElementById('stars-summary').innerHTML =
      '<strong>'+entries.length+'</strong> repos with star data \\u00b7 ' +
      '<strong>'+fmtStars(total)+'</strong> total stars \\u00b7 ' +
      'Median: <strong>'+fmtStars(median)+'</strong> \\u00b7 ' +
      'Top 5: '+top5;
  }};
  document.head.appendChild(script);
}}

// Render stars chart when tab is clicked
document.querySelector('.tab[data-tab="stars"]').addEventListener('click', renderStarsChart);

// Render languages tab when clicked
document.querySelector('.tab[data-tab="languages"]').addEventListener('click', () => {{
  renderLangEntityChips();
  renderLanguages();
}});

// ── What's New ──
const CHANGELOG = {changelog_json};

let wnPeriod = 30; // days
function renderWhatsNew() {{
  const chips = document.getElementById('wn-chips');
  const timeline = document.getElementById('whats-new-timeline');
  const periods = [7, 14, 30, 90];
  chips.innerHTML = periods.map(d =>
    '<span class="chip'+(wnPeriod===d?' active':'')+'" data-wn-period="'+d+'">'+d+' days</span>'
  ).join('');
  chips.querySelectorAll('.chip').forEach(chip => {{
    chip.addEventListener('click', () => {{
      wnPeriod = parseInt(chip.dataset.wnPeriod);
      renderWhatsNew();
    }});
  }});

  const cutoff = Date.now() - wnPeriod*24*60*60*1000;

  // Combine changelog entries with tracker updatedAt fallback
  let items = [];

  // Add changelog diff entries (from state comparison)
  CHANGELOG.forEach(e => {{
    const ts = new Date(e.date).getTime();
    if(ts >= cutoff) items.push({{ts, date: e.date, title: e.title, detail: e.detail, num: e.issue}});
  }});

  // Add tracker updatedAt entries not already covered by changelog
  const changelogIssues = new Set(CHANGELOG.map(e => e.issue));
  DATA.forEach(t => {{
    if(changelogIssues.has(t.n)) return;
    if(!t.u) return;
    const ts = new Date(t.u).getTime();
    if(ts >= cutoff) {{
      const title = t.t.replace(/positive interoperability( tracker)?/gi,'').replace(/tracker/gi,'').trim();
      const appCount = t.r.length;
      items.push({{ts, date: t.u, title: title, detail: appCount+' implementations tracked', num: t.n}});
    }}
  }});

  items.sort((a,b) => b.ts - a.ts);

  if(!items.length) {{
    timeline.innerHTML = '<div class="empty-state">No updates in the last '+wnPeriod+' days</div>';
    return;
  }}

  timeline.innerHTML = '<div style="color:var(--text2);font-size:0.8rem;margin-bottom:1rem">'+items.length+' updates in the last '+wnPeriod+' days</div>' + items.map(e => {{
    const d = new Date(e.date);
    const dateStr = d.toLocaleDateString('en-US', {{month:'short', day:'numeric'}});
    return '<div class="wn-item">' +
      '<div class="wn-date">'+dateStr+'</div>' +
      '<div class="wn-body">' +
      '<a class="wn-title" href="'+ISSUE_BASE+e.num+'" target="_blank" rel="noopener" style="display:block;color:inherit;text-decoration:none">'+esc(e.title)+' <span style="color:var(--text2);font-size:0.75rem">#'+e.num+'</span></a>' +
      '<div class="wn-detail">'+esc(e.detail)+'</div>' +
      '</div></div>';
  }}).join('') + '<div style="text-align:center;color:var(--text2);font-size:0.8rem;padding:2rem 0;border-top:1px solid var(--border);margin-top:0.5rem">End of updates \\u00b7 showing '+items.length+' of '+DATA.length+' trackers</div>';
}}
document.querySelector('.tab[data-tab="whats-new"]').addEventListener('click', renderWhatsNew);
</script>
</body>
</html>'''


# ── State Diffing (changelog) ─────────────────────────────────────────────────

STATE_PATH = os.path.join(os.path.dirname(__file__), "prev_state.json")

def load_prev_state():
    """Load previous tracker state for diffing."""
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, ValueError) as e:
            print(f"  WARNING: Malformed {STATE_PATH}: {e}, starting fresh")
    return {}


def save_state(trackers):
    """Save current tracker state for next build's diff."""
    state = {}
    for t in trackers:
        apps = {}
        for r in t.get("r", []):
            apps[r["a"].lower()] = {
                "name": r["a"],
                "cells": r["c"],
            }
        state[str(t["n"])] = {
            "title": t["t"],
            "apps": apps,
            "updatedAt": t.get("u", ""),
        }
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, separators=(",", ":"))
    print(f"Saved state for {len(state)} trackers to {STATE_PATH}")


def diff_trackers(trackers, prev_state, app_langs=None):
    """Compare current trackers against previous state. Returns changelog entries."""
    changelog = []
    now_iso = datetime.now(timezone.utc).isoformat()
    langs = app_langs or {}

    for t in trackers:
        num = str(t["n"])
        title = t["t"].replace("Positive Interoperability Tracker", "").replace("positive interoperability tracker", "").replace("Tracker", "").replace("tracker", "").strip()
        title = re.sub(r'\s+', ' ', title).strip(' -–—:')
        prev = prev_state.get(num)

        if not prev:
            # New tracker — collect languages from all apps
            app_names = [r["a"] for r in t.get("r", [])]
            entry_langs = sorted({langs[a.lower()].lower() for a in app_names if langs.get(a.lower())})
            detail = f"New tracker with {len(t['r'])} implementations" if t["r"] else "New tracker"
            changelog.append({
                "date": t.get("u", now_iso),
                "issue": t["n"],
                "title": title,
                "detail": detail,
                "langs": entry_langs,
            })
            continue

        prev_apps = prev.get("apps", {})
        cur_apps = {r["a"].lower(): r for r in t.get("r", [])}

        # Find new apps added
        new_apps = [cur_apps[k]["a"] for k in cur_apps if k not in prev_apps]

        # Find status changes
        changed = []
        for k in cur_apps:
            if k not in prev_apps:
                continue
            cur_cells = cur_apps[k].get("c", {})
            prev_cells = prev_apps[k].get("cells", {})
            for col, val in cur_cells.items():
                old_val = prev_cells.get(col, "")
                if val != old_val:
                    changed.append(cur_apps[k]["a"])
                    break

        details = []
        if new_apps:
            details.append(f"Added: {', '.join(new_apps[:5])}")
        if changed:
            details.append(f"Updated: {', '.join(changed[:5])}")

        if details:
            # Collect languages for apps mentioned in this entry
            mentioned = new_apps + changed
            entry_langs = sorted({langs[a.lower()].lower() for a in mentioned if langs.get(a.lower())})
            changelog.append({
                "date": t.get("u", now_iso),
                "issue": t["n"],
                "title": title,
                "detail": "; ".join(details),
                "langs": entry_langs,
            })

    changelog.sort(key=lambda e: e["date"], reverse=True)
    return changelog


# ── Atom Feed Generation ─────────────────────────────────────────────────────

def generate_feed(trackers, changelog):
    """Generate an Atom feed from tracker updates and changelog."""
    from xml.sax.saxutils import escape as xml_escape

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    feed_url = "https://nostrability.github.io/nostrability/feed.xml"
    site_url = "https://nostrability.github.io/nostrability/"

    entries_xml = []

    # Changelog entries (specific diffs)
    seen_issues = set()
    for entry in changelog[:50]:
        issue_num = entry["issue"]
        if issue_num in seen_issues:
            continue
        seen_issues.add(issue_num)
        entry_id = f"tag:nostrability.github.io,2024:issue-{issue_num}-{entry['date'][:10]}"
        updated = entry["date"]
        if not updated.endswith("Z") and "+" not in updated:
            updated = updated.rstrip("Z") + "Z" if "T" in updated else updated + "T00:00:00Z"
        entries_xml.append(f"""  <entry>
    <id>{xml_escape(entry_id)}</id>
    <title>{xml_escape(entry['title'])}</title>
    <link href="{ISSUE_URL_BASE}{issue_num}" rel="alternate"/>
    <updated>{xml_escape(updated)}</updated>
    <summary>{xml_escape(entry['detail'])}</summary>
  </entry>""")

    # Fallback: recently updated trackers not in changelog
    for t in sorted(trackers, key=lambda x: x.get("u", ""), reverse=True)[:30]:
        if t["n"] in seen_issues:
            continue
        if not t.get("u"):
            continue
        seen_issues.add(t["n"])
        title = t["t"].replace("Positive Interoperability Tracker", "").replace("Tracker", "").strip()
        title = re.sub(r'\s+', ' ', title).strip(' -–—:')
        entry_id = f"tag:nostrability.github.io,2024:issue-{t['n']}-{t['u'][:10]}"
        updated = t["u"]
        if not updated.endswith("Z") and "+" not in updated:
            updated = updated.rstrip("Z") + "Z" if "T" in updated else updated + "T00:00:00Z"
        entries_xml.append(f"""  <entry>
    <id>{xml_escape(entry_id)}</id>
    <title>{xml_escape(title)}</title>
    <link href="{ISSUE_URL_BASE}{t['n']}" rel="alternate"/>
    <updated>{xml_escape(updated)}</updated>
    <summary>{len(t.get('r', []))} implementations tracked</summary>
  </entry>""")

    feed_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Nostrability Updates</title>
  <subtitle>Nostr app interoperability tracker updates</subtitle>
  <link href="{site_url}" rel="alternate"/>
  <link href="{feed_url}" rel="self"/>
  <id>tag:nostrability.github.io,2024:feed</id>
  <updated>{now_iso}</updated>
  <author><name>Nostrability</name></author>
{chr(10).join(entries_xml)}
</feed>
"""
    return feed_xml


# ── Output ────────────────────────────────────────────────────────────────────

def write_output(html, feed_xml=None, changelog=None):
    """Write HTML and optional feed to _site/."""
    os.makedirs("_site", exist_ok=True)
    with open("_site/index.html", "w", encoding="utf-8") as f:
        f.write(html)
    print("Wrote _site/index.html")
    if feed_xml:
        with open("_site/feed.xml", "w", encoding="utf-8") as f:
            f.write(feed_xml)
        print("Wrote _site/feed.xml")
    with open("_site/changelog.json", "w", encoding="utf-8") as f:
        json.dump(changelog if changelog is not None else [], f, separators=(",", ":"))
    print(f"Wrote _site/changelog.json ({len(changelog) if changelog else 0} entries)")


def load_review_queue():
    """Load the review queue JSON file if it exists."""
    queue_path = os.path.join(os.path.dirname(__file__), "review_queue.json")
    if os.path.exists(queue_path):
        with open(queue_path, encoding="utf-8") as f:
            items = json.load(f)
        print(f"Loaded {len(items)} review queue items")
        return items
    return []


def main():
    issues = fetch_issues()
    trackers, non_trackers = process_issues(issues)
    review_queue = load_review_queue()

    # Collect app URLs, fetch stars, gather platforms
    app_urls = collect_app_urls(trackers)
    app_stars, app_langs = fetch_github_metadata(app_urls)
    schemata_kinds, schemata_validators, schemata_nips = fetch_schemata_stats()
    sherlock_fail_pct = fetch_sherlock_stats()

    # Diff against previous state for changelog
    prev_state = load_prev_state()
    changelog = diff_trackers(trackers, prev_state, app_langs)
    if changelog:
        print(f"Generated {len(changelog)} changelog entries")
    save_state(trackers)

    # Generate Atom feed
    feed_xml = generate_feed(trackers, changelog)

    html = render_dashboard(trackers, non_trackers, review_queue,
                            app_urls, app_stars, app_langs, changelog,
                            schemata_kinds, schemata_validators,
                            sherlock_fail_pct, schemata_nips)
    write_output(html, feed_xml, changelog)
    print("Done!")


if __name__ == "__main__":
    main()
