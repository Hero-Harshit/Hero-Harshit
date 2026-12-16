import os
import re
import json
import math
import base64
import urllib.request
import textwrap
from datetime import datetime, timezone, timedelta
from html import escape

USERNAME = "Hero-Harshit"
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
IST = timezone(timedelta(hours=5, minutes=30))

# Language colors & display metadata
LANG_META = {
    "JavaScript": {"bg": "#e3c342", "fg": "#18181b", "short": "JS"},
    "TypeScript": {"bg": "#3178c6", "fg": "#ffffff", "short": "TS"},
    "HTML":       {"bg": "#e34f26", "fg": "#ffffff", "short": "HTML"},
    "Python":     {"bg": "#3572a5", "fg": "#ffffff", "short": "PY"},
    "CSS":        {"bg": "#7b61ff", "fg": "#ffffff", "short": "CSS"},
    "Java":       {"bg": "#b07219", "fg": "#ffffff", "short": "JAVA"},
}
DEFAULT_LANG_META = {"bg": "#6e7681", "fg": "#ffffff", "short": "CODE"}


def http_get(url, headers=None):
    req_headers = {"User-Agent": "Mozilla/5.0 (Hero-Harshit-Profile-Sync)"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read(), dict(resp.headers)


def fetch_github_rest(path):
    url = f"https://api.github.com{path}"
    headers = {"Accept": "application/vnd.github+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    data, _ = http_get(url, headers)
    return json.loads(data.decode("utf-8"))


def fetch_graphql(query, variables=None):
    if not GITHUB_TOKEN:
        return None
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    req = urllib.request.Request("https://api.github.com/graphql", data=payload, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8")).get("data", {})
    except Exception as e:
        print(f"GraphQL fallback: {e}")
        return None


def fetch_avatar_data_uri(avatar_url):
    if not avatar_url:
        return ""
    # Request a crisp 240x240 avatar to keep SVG size compact and fast to load
    sep = "&" if "?" in avatar_url else "?"
    sized_url = f"{avatar_url}{sep}s=240"
    try:
        raw, hdrs = http_get(sized_url)
        ctype = hdrs.get("Content-Type", "image/jpeg").split(";")[0].strip()
        if not ctype.startswith("image/"):
            ctype = "image/jpeg"
        b64 = base64.b64encode(raw).decode("ascii")
        return f"data:{ctype};base64,{b64}"
    except Exception as e:
        print(f"Avatar fetch failed: {e}")
        return ""


def fetch_profile_and_repos():
    user = fetch_github_rest(f"/users/{USERNAME}")
    repos = []
    page = 1
    while True:
        batch = fetch_github_rest(f"/users/{USERNAME}/repos?per_page=100&page={page}&sort=updated")
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return user, repos


def fetch_contributions(created_at_str=""):
    """
    Fetches all-time contributions across every year from account creation to now.
    Returns (all_time_contributions, current_streak, longest_streak, active_days).
    Uses GraphQL when GITHUB_TOKEN is present; falls back to GitHub's public contributions HTML.
    """
    start_year = 2025
    if created_at_str and len(created_at_str) >= 4 and created_at_str[:4].isdigit():
        start_year = int(created_at_str[:4])
    current_year = datetime.now(IST).year

    all_days = {}
    all_time_total = 0

    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                contributionCount
                date
              }
            }
          }
        }
      }
    }
    """

    for yr in range(start_year, current_year + 1):
        used_gql = False
        if GITHUB_TOKEN:
            gql_data = fetch_graphql(
                query,
                {
                    "login": USERNAME,
                    "from": f"{yr}-01-01T00:00:00Z",
                    "to": f"{yr}-12-31T23:59:59Z",
                },
            )
            if gql_data and gql_data.get("user"):
                cal = gql_data["user"]["contributionsCollection"]["contributionCalendar"]
                all_time_total += cal.get("totalContributions", 0)
                for w in cal.get("weeks", []):
                    for d in w.get("contributionDays", []):
                        all_days[d["date"]] = d.get("contributionCount", 0)
                used_gql = True

        if not used_gql:
            raw, _ = http_get(f"https://github.com/users/{USERNAME}/contributions?from={yr}-01-01&to={yr}-12-31")
            html = raw.decode("utf-8", errors="ignore")
            m = re.search(rf"([\d,]+)\s+contributions?\s+in\s+{yr}", html)
            if m:
                all_time_total += int(m.group(1).replace(",", ""))
            for dt_str, lvl_str in re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', html):
                all_days[dt_str] = 1 if int(lvl_str) > 0 else 0

    sorted_days = sorted(all_days.items(), key=lambda x: x[0])

    # True all-time longest streak
    longest_streak = 0
    run = 0
    for _, cnt in sorted_days:
        if cnt > 0:
            run += 1
            if run > longest_streak:
                longest_streak = run
        else:
            run = 0

    # Current streak (allowing today in IST to still have 0 commits so far)
    today_str = datetime.now(IST).strftime("%Y-%m-%d")
    current_streak = 0
    started = False
    for dt_str, cnt in reversed(sorted_days):
        if dt_str > today_str:
            continue
        if cnt > 0:
            current_streak += 1
            started = True
        else:
            if started:
                break
            if dt_str == today_str:
                continue
            break

    active_days = sum(1 for _, cnt in sorted_days if cnt > 0)
    return all_time_total, current_streak, longest_streak, active_days


def language_icon_svg(lang, cx, cy, r):
    """Renders a crisp, centered vector badge/icon inside a node circle."""
    meta = LANG_META.get(lang, DEFAULT_LANG_META)
    fg = meta["fg"]
    scale = r / 22.0

    if lang == "JavaScript":
        return (
            f'<rect x="{cx - 10*scale:.1f}" y="{cy - 10*scale:.1f}" '
            f'width="{20*scale:.1f}" height="{20*scale:.1f}" rx="{3*scale:.1f}" '
            f'fill="#18181b" fill-opacity="0.16"/>'
            f'<text x="{cx:.1f}" y="{cy + 5.5*scale:.1f}" text-anchor="middle" '
            f'font-family="Segoe UI, Ubuntu, sans-serif" font-weight="800" '
            f'font-size="{15*scale:.1f}" fill="{fg}">JS</text>'
        )
    if lang == "TypeScript":
        return (
            f'<rect x="{cx - 10*scale:.1f}" y="{cy - 10*scale:.1f}" '
            f'width="{20*scale:.1f}" height="{20*scale:.1f}" rx="{3*scale:.1f}" '
            f'fill="#ffffff" fill-opacity="0.16"/>'
            f'<text x="{cx:.1f}" y="{cy + 5.5*scale:.1f}" text-anchor="middle" '
            f'font-family="Segoe UI, Ubuntu, sans-serif" font-weight="800" '
            f'font-size="{15*scale:.1f}" fill="{fg}">TS</text>'
        )
    if lang == "HTML":
        s = scale
        return (
            f'<g transform="translate({cx:.1f}, {cy:.1f}) scale({s:.3f})">'
            f'<path d="M-9,-10 L9,-10 L7.4,7.6 L0,10.2 L-7.4,7.6 Z" fill="#ffffff" fill-opacity="0.22"/>'
            f'<text x="0" y="4.5" text-anchor="middle" font-family="Segoe UI, sans-serif" '
            f'font-weight="900" font-size="13" fill="#ffffff">5</text>'
            f'</g>'
        )
    if lang == "CSS":
        s = scale
        return (
            f'<g transform="translate({cx:.1f}, {cy:.1f}) scale({s:.3f})">'
            f'<path d="M-9,-10 L9,-10 L7.4,7.6 L0,10.2 L-7.4,7.6 Z" fill="#ffffff" fill-opacity="0.22"/>'
            f'<text x="0" y="4.5" text-anchor="middle" font-family="Segoe UI, sans-serif" '
            f'font-weight="900" font-size="13" fill="#ffffff">3</text>'
            f'</g>'
        )
    if lang == "Python":
        s = scale * 0.9
        return (
            f'<g transform="translate({cx:.1f}, {cy:.1f}) scale({s:.3f})">'
            f'<path d="M0,-11 C-5.5,-11 -5.2,-8.6 -5.2,-8.6 L-5.2,-6 L0.2,-6 L0.2,-5 L-7.4,-5 '
            f'C-7.4,-5 -11,-5.4 -11,0 C-11,5.4 -7.8,5.2 -7.8,5.2 L-6,5.2 L-6,2.3 '
            f'C-6,2.3 -6.1,-0.9 -2.8,-0.9 L2.6,-0.9 C2.6,-0.9 5.6,-0.8 5.6,-3.8 L5.6,-8.2 '
            f'C5.6,-8.2 6.1,-11 0,-11 Z M-3,-9.3 A1,1 0 1,1 -3,-7.3 A1,1 0 1,1 -3,-9.3 Z" fill="#ffd43b"/>'
            f'<path d="M0,11 C5.5,11 5.2,8.6 5.2,8.6 L5.2,6 L-0.2,6 L-0.2,5 L7.4,5 '
            f'C7.4,5 11,5.4 11,0 C11,-5.4 7.8,-5.2 7.8,-5.2 L6,-5.2 L6,-2.3 '
            f'C6,-2.3 6.1,0.9 2.8,0.9 L-2.6,0.9 C-2.6,0.9 -5.6,0.8 -5.6,3.8 L-5.6,8.2 '
            f'C-5.6,8.2 -6.1,11 0,11 Z M3,9.3 A1,1 0 1,1 3,7.3 A1,1 0 1,1 3,9.3 Z" fill="#ffffff"/>'
            f'</g>'
        )
    if lang == "Java":
        s = scale * 0.95
        return (
            f'<g transform="translate({cx:.1f}, {cy:.1f}) scale({s:.3f})" fill="none" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round">'
            f'<path d="M-5,1 L4,1 L3,7 C2.8,8.5 1.5,9.5 -0.5,9.5 C-2.5,9.5 -3.8,8.5 -4,7 Z" fill="#ffffff" fill-opacity="0.22"/>'
            f'<path d="M4,2 C6.5,2 6.5,5.5 4,5.5"/>'
            f'<path d="M-2,-2 C-3,-4 -1,-5 -2,-7"/>'
            f'<path d="M1.5,-2 C0.5,-4 2.5,-5 1.5,-7"/>'
            f'<line x1="-6" y1="10.5" x2="5" y2="10.5"/>'
            f'</g>'
        )
    return (
        f'<text x="{cx:.1f}" y="{cy + 4.5*scale:.1f}" text-anchor="middle" '
        f'font-family="monospace" font-weight="700" font-size="{11*scale:.1f}" fill="{fg}">&lt;/&gt;</text>'
    )


def build_project_map_svg(user, repos, avatar_uri):
    non_fork = [r for r in repos if not r.get("fork")]

    # Count languages across all non-fork repos
    lang_counts = {}
    for r in non_fork:
        lg = r.get("language")
        if lg:
            lang_counts[lg] = lang_counts.get(lg, 0) + 1
    sorted_langs = sorted(lang_counts.items(), key=lambda x: (-x[1], x[0]))[:6]

    # Select top nodes for a clean, readable map (up to 16 repos with a primary language)
    candidates = [r for r in non_fork if r.get("name") != USERNAME and r.get("language")]
    candidates.sort(key=lambda r: (r.get("stargazers_count", 0), r.get("updated_at", "")), reverse=True)
    selected = candidates[:16]

    W, H = 820, 535
    CX, CY = W / 2.0, 304.0  # Generous top clearance below subtitle (y=80)
    CENTER_R = 27.0

    # Deterministic initial placement in two concentric rings grouped by language
    lang_order = {lg: idx for idx, (lg, _) in enumerate(sorted_langs)}
    selected_sorted = sorted(
        selected,
        key=lambda r: (lang_order.get(r.get("language"), 99), -r.get("stargazers_count", 0), r["name"])
    )

    nodes = []
    n = len(selected_sorted)
    for i, r in enumerate(selected_sorted):
        stars = r.get("stargazers_count", 0)
        rad = 22.0
        angle = (2 * math.pi * i / max(n, 1)) - math.pi / 2.0
        ring_dist = 115.0 if (i % 2 == 0) else 192.0
        if stars >= 2 and i % 3 == 0:
            ring_dist = 160.0
        x = CX + ring_dist * math.cos(angle) * 1.38
        y = CY + ring_dist * math.sin(angle) * 0.94
        label_w = max(rad * 2.0, len(r["name"]) * 6.4 + 10.0)
        nodes.append({
            "repo": r,
            "name": r["name"],
            "lang": r.get("language"),
            "topics": set(r.get("topics") or []),
            "stars": stars,
            "r": rad,
            "lw": label_w,
            "x": x,
            "y": y,
        })

    # Bounds keeping every node + label strictly away from header & bottom edge
    MIN_X, MAX_X = 88.0, W - 88.0
    MIN_Y, MAX_Y = 132.0, H - 46.0

    # Iterative bounding-box + radial collision resolution so zero nodes or labels overlap
    for _ in range(260):
        # Repel from center avatar (including space for label below)
        for nd in nodes:
            dx = nd["x"] - CX
            dy = (nd["y"] + 8.0) - CY
            dist = math.hypot(dx, dy) or 0.01
            min_d = CENTER_R + nd["r"] + 40.0
            if dist < min_d:
                push = (min_d - dist) * 0.45
                nd["x"] += (dx / dist) * push
                nd["y"] += (dy / dist) * push

        # Repel node pairs accounting for circle + bottom label width/height
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                a, b = nodes[i], nodes[j]
                dx = b["x"] - a["x"]
                dy = b["y"] - a["y"]
                req_x = (a["lw"] + b["lw"]) * 0.5 + 14.0
                req_y = a["r"] + b["r"] + 34.0
                ox = req_x - abs(dx)
                oy = req_y - abs(dy)
                if ox > 0 and oy > 0:
                    if ox < oy * 1.6:
                        sgn = 1.0 if dx >= 0 else -1.0
                        shift = ox * 0.28 * sgn
                        a["x"] -= shift
                        b["x"] += shift
                    else:
                        sgn = 1.0 if dy >= 0 else -1.0
                        shift = oy * 0.35 * sgn
                        a["y"] -= shift
                        b["y"] += shift

                # Also enforce minimum radial separation between circles
                dist = math.hypot(b["x"] - a["x"], b["y"] - a["y"]) or 0.01
                min_r = a["r"] + b["r"] + 36.0
                if dist < min_r:
                    push = (min_r - dist) * 0.35
                    ux, uy = (b["x"] - a["x"]) / dist, (b["y"] - a["y"]) / dist
                    a["x"] -= ux * push
                    a["y"] -= uy * push
                    b["x"] += ux * push
                    b["y"] += uy * push

        # Clamp strictly within safe canvas bounds (with half-label margin)
        for nd in nodes:
            half_w = max(56.0, nd["lw"] * 0.5 + 12.0)
            nd["x"] = max(half_w, min(W - half_w, nd["x"]))
            nd["y"] = max(MIN_Y, min(MAX_Y, nd["y"]))

    # Build edges: connect nodes sharing a language or topic, plus soft tethers to center
    edges_svg = []
    for nd in nodes:
        edges_svg.append(
            f'<line x1="{CX:.1f}" y1="{CY:.1f}" x2="{nd["x"]:.1f}" y2="{nd["y"]:.1f}" '
            f'stroke="#30363d" stroke-width="1" stroke-opacity="0.45"/>'
        )

    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            a, b = nodes[i], nodes[j]
            shared_lang = a["lang"] and a["lang"] == b["lang"]
            shared_topics = len(a["topics"] & b["topics"]) > 0
            if shared_lang or shared_topics:
                color = LANG_META.get(a["lang"], DEFAULT_LANG_META)["bg"] if shared_lang else "#8b949e"
                opacity = "0.34" if shared_lang else "0.18"
                edges_svg.append(
                    f'<line x1="{a["x"]:.1f}" y1="{a["y"]:.1f}" x2="{b["x"]:.1f}" y2="{b["y"]:.1f}" '
                    f'stroke="{color}" stroke-width="1.15" stroke-opacity="{opacity}"/>'
                )

    # Render nodes
    nodes_svg = []
    for nd in nodes:
        meta = LANG_META.get(nd["lang"], DEFAULT_LANG_META)
        x, y, r = nd["x"], nd["y"], nd["r"]
        icon = language_icon_svg(nd["lang"], x, y, r)
        label_y = y + r + 14.0
        nodes_svg.append(
            f'<g>\n'
            f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="{r + 2:.1f}" fill="#0d1117" fill-opacity="0.85"/>\n'
            f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{meta["bg"]}" stroke="#0d1117" stroke-width="2"/>\n'
            f'  {icon}\n'
            f'  <text x="{x:.1f}" y="{label_y:.1f}" text-anchor="middle" class="node-label">{escape(nd["name"])}</text>\n'
            f'</g>'
        )

    # Legend row centered cleanly at bottom
    legend_items = []
    spacing = 122
    total_w = len(sorted_langs) * spacing
    start_x = (W - total_w) / 2.0 + 18
    ly = H - 26
    for idx, (lg, cnt) in enumerate(sorted_langs):
        lx = start_x + idx * spacing
        meta = LANG_META.get(lg, DEFAULT_LANG_META)
        mini_icon = language_icon_svg(lg, lx, ly - 4, 9.5)
        legend_items.append(
            f'<g>\n'
            f'  <circle cx="{lx:.1f}" cy="{ly - 4:.1f}" r="9.5" fill="{meta["bg"]}"/>\n'
            f'  {mini_icon}\n'
            f'  <text x="{lx + 15:.1f}" y="{ly:.1f}" class="legend-text">{escape(lg)} · {cnt}</text>\n'
            f'</g>'
        )

    avatar_markup = ""
    if avatar_uri:
        avatar_markup = (
            f'<image href="{avatar_uri}" x="{CX - CENTER_R:.1f}" y="{CY - CENTER_R:.1f}" '
            f'width="{CENTER_R * 2:.1f}" height="{CENTER_R * 2:.1f}" '
            f'clip-path="url(#centerAvatarClip)" preserveAspectRatio="xMidYMid slice"/>'
        )
    else:
        avatar_markup = f'<circle cx="{CX:.1f}" cy="{CY:.1f}" r="{CENTER_R:.1f}" fill="#21262d"/>'

    svg = f"""<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <radialGradient id="mapGlow" cx="50%" cy="52%" r="55%">
      <stop offset="0%" stop-color="#17202b" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#0d1117" stop-opacity="1"/>
    </radialGradient>
    <clipPath id="centerAvatarClip">
      <circle cx="{CX:.1f}" cy="{CY:.1f}" r="{CENTER_R:.1f}"/>
    </clipPath>
  </defs>
  <style>
    .eyebrow {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 11px; font-weight: 700; letter-spacing: 1.8px; fill: #3fb950; }}
    .title {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 22px; font-weight: 700; fill: #f0f6fc; }}
    .subtitle {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 13px; font-weight: 400; fill: #8b949e; }}
    .node-label {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 10.5px; font-weight: 600; fill: #e6edf3; }}
    .node-stars {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 10px; font-weight: 500; fill: #8b949e; }}
    .legend-text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 12px; font-weight: 500; fill: #c9d1d9; }}
    .watermark {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 10px; fill: #484f58; }}
  </style>

  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="url(#mapGlow)" stroke="#21262d" stroke-width="1"/>

  <!-- Header -->
  <text x="32" y="34" class="eyebrow">PROJECT MAP</text>
  <text x="32" y="60" class="title">Everything I build, and how it connects</text>
  <text x="32" y="80" class="subtitle">Lines join projects that share a language or topics.</text>

  <!-- Network Edges -->
  <g>
    {chr(10).join("    " + e for e in edges_svg)}
  </g>

  <!-- Repository Nodes -->
  {chr(10).join("  " + n_svg for n_svg in nodes_svg)}

  <!-- Center Dynamic GitHub Avatar -->
  <circle cx="{CX:.1f}" cy="{CY:.1f}" r="{CENTER_R + 3:.1f}" fill="#0d1117" stroke="#30363d" stroke-width="2"/>
  {avatar_markup}
  <circle cx="{CX:.1f}" cy="{CY:.1f}" r="{CENTER_R:.1f}" fill="none" stroke="#f0f6fc" stroke-opacity="0.25" stroke-width="1.5"/>
</svg>"""
    with open("project-map.svg", "w", encoding="utf-8") as f:
        f.write(svg)
    print("Generated project-map.svg")


def compass_rose_svg(cx, cy):
    return f"""  <g transform="translate({cx}, {cy})">
    <circle cx="0" cy="0" r="18" fill="#faf4e6" stroke="#d9ccb4" stroke-width="1.2"/>
    <circle cx="0" cy="0" r="14" fill="none" stroke="#e4d9c3" stroke-width="0.8"/>
    <polygon points="0,-13 3.2,-2.2 0,0 -3.2,-2.2" fill="#c94a38"/>
    <polygon points="0,13 3.2,2.2 0,0 -3.2,2.2" fill="#9c8f7b"/>
    <polygon points="13,0 2.2,3.2 0,0 2.2,-3.2" fill="#c7bba4"/>
    <polygon points="-13,0 -2.2,3.2 0,0 -2.2,-3.2" fill="#c7bba4"/>
    <circle cx="0" cy="0" r="2.2" fill="#fbf7ee" stroke="#c94a38" stroke-width="1.2"/>
  </g>"""


def parchment_grid_defs(prefix, w, h):
    return f"""  <defs>
    <pattern id="{prefix}Grid" width="22" height="22" patternUnits="userSpaceOnUse">
      <path d="M 22 0 L 0 0 0 22" fill="none" stroke="#ebe2ce" stroke-width="0.9"/>
    </pattern>
  </defs>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="12" fill="#fbf7ee" stroke="#dfd4bc" stroke-width="1"/>
  <rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="11.5" fill="url(#{prefix}Grid)"/>"""


def build_cartographer_svg(user, repos, avatar_uri):
    W, H = 820, 224
    display_name = user.get("name") or USERNAME

    ax, ay, ar = 720, 114, 54
    avatar_markup = (
        f'<image href="{avatar_uri}" x="{ax - ar}" y="{ay - ar}" width="{ar*2}" height="{ar*2}" '
        f'clip-path="url(#cartoAvatarClip)" preserveAspectRatio="xMidYMid slice"/>'
        if avatar_uri
        else f'<circle cx="{ax}" cy="{ay}" r="{ar}" fill="#21262d"/>'
    )

    svg = f"""<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <pattern id="cartoGrid" width="22" height="22" patternUnits="userSpaceOnUse">
      <path d="M 22 0 L 0 0 0 22" fill="none" stroke="#161b22" stroke-width="0.9"/>
    </pattern>
    <clipPath id="cartoAvatarClip">
      <circle cx="{ax}" cy="{ay}" r="{ar}"/>
    </clipPath>
  </defs>
  <style>
    .eyebrow {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 11px; font-weight: 700; letter-spacing: 1.8px; fill: #3fb950; }}
    .name {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 29px; font-weight: 800; fill: #f0f6fc; letter-spacing: -0.3px; }}
    .bio {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 13.8px; font-weight: 400; fill: #c9d1d9; }}
    .meta {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; font-weight: 600; fill: #8b949e; }}
  </style>

  <rect x="0.6" y="0.6" width="{W - 1.2}" height="{H - 1.2}" rx="12" fill="#0d1117" stroke="#d4af37" stroke-opacity="0.7" stroke-width="1.2"/>
  <rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="11.5" fill="url(#cartoGrid)"/>

  <text x="36" y="40" class="eyebrow">FULLSTACK AI ENGINEER</text>
  <text x="36" y="80" class="name">{escape(display_name)}</text>
  <text x="36" y="110" class="bio">IIT Kharagpur · Specialization in Agentic AI · Claude Certified Developer &amp; Architect.</text>
  <text x="36" y="131" class="bio">Building software as tools for human expression.</text>

  <text x="36" y="168" class="meta">4 Internships  ·  16 Projects  ·  27 Certifications</text>
  <text x="36" y="188" class="meta">100+ LinkedIn Followers  ·  1600+ LeetCode Rating  ·  2000+ Contributions</text>

  <circle cx="{ax}" cy="{ay}" r="{ar + 3}" fill="#0d1117" stroke="#3fb950" stroke-width="2.5"/>
  {avatar_markup}
</svg>"""
    with open("cartographer.svg", "w", encoding="utf-8") as f:
        f.write(svg)
    print("Generated cartographer.svg")


def load_local_image_uri(rel_path):
    full_path = os.path.join(os.path.dirname(__file__), rel_path)
    if not os.path.exists(full_path):
        return ""
    with open(full_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    ext = os.path.splitext(rel_path)[1].lower()
    mime = "image/png" if ext == ".png" else "image/jpeg"
    return f"data:{mime};base64,{b64}"


def build_upclose_cards(repos):
    c_shot_uri = load_local_image_uri("screenshots/climacore.jpg")
    m_shot_uri = load_local_image_uri("screenshots/monever.jpg")
    p_shot_uri = load_local_image_uri("screenshots/pantrypal.jpg")

    W, H = 820, 236
    IMG_W, IMG_H = 380, 198
    IMG_X, IMG_Y = 8, 12

    projects = [
        (
            "upclose-climacore.svg",
            "AI CLIMATE RISK INTELLIGENCE",
            "Clima Core",
            "A proactive AI climate risk intelligence platform for India's infrastructure, combining multi-hazard modeling, 90% conformal prediction bands, and multi-agent reasoning.",
            "clima-core-weather-assistance.vercel.app",
            c_shot_uri,
            "cClip",
        ),
        (
            "upclose-monever.svg",
            "HHI HACKATHON WINNER (2ND RANK)",
            "Monever",
            "Started as a hackathon submission and grew into an offline-first, privacy-focused finance tracker built with zero backend dependencies and a late-1990s desktop aesthetic.",
            "monever.vercel.app",
            m_shot_uri,
            "mClip",
        ),
        (
            "upclose-pantrypal.svg",
            "SMART MEAL PLANNER",
            "PantryPal Pro",
            "An AI-powered smart kitchen and recipe assistant that scans your pantry ingredients and generates tailored meals around your dietary goals to reduce food waste.",
            "pantrypalpro.vercel.app",
            p_shot_uri,
            "pClip",
        ),
    ]

    for idx, (filename, eyebrow, title, desc, domain, shot_uri, clip_id) in enumerate(projects):
        if idx % 2 == 0:
            img_x, text_x = 8, 418
        else:
            img_x, text_x = W - IMG_W - 8, 12

        desc_lines = textwrap.wrap(desc, width=48)[:4]
        desc_svg = "\n".join(
            f'  <text x="{text_x}" y="{106 + i * 21}" class="proj-desc">{escape(line)}</text>'
            for i, line in enumerate(desc_lines)
        )
        img_markup = (
            f'<image href="{shot_uri}" x="{img_x}" y="{IMG_Y}" width="{IMG_W}" height="{IMG_H}" '
            f'clip-path="url(#{clip_id})" preserveAspectRatio="xMidYMin slice"/>'
            if shot_uri
            else f'<rect x="{img_x}" y="{IMG_Y}" width="{IMG_W}" height="{IMG_H}" rx="10" fill="#161b22"/>'
        )
        svg = f"""<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <clipPath id="{clip_id}">
      <rect x="{img_x}" y="{IMG_Y}" width="{IMG_W}" height="{IMG_H}" rx="10"/>
    </clipPath>
  </defs>
  <style>
    .eyebrow {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 11px; font-weight: 700; letter-spacing: 1.6px; fill: #3fb950; }}
    .proj-title {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 27px; font-weight: 800; fill: #f0f6fc; letter-spacing: -0.4px; }}
    .proj-desc {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 14px; font-weight: 400; fill: #c9d1d9; }}
    .proj-url {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; font-weight: 500; fill: #8b949e; }}
  </style>

  {img_markup}
  <rect x="{img_x}" y="{IMG_Y}" width="{IMG_W}" height="{IMG_H}" rx="10" fill="none" stroke="#30363d" stroke-width="1"/>

  <text x="{text_x}" y="34" class="eyebrow">{escape(eyebrow)}</text>
  <text x="{text_x}" y="70" class="proj-title">{escape(title)}</text>
{desc_svg}
  <text x="{text_x}" y="204" class="proj-url">{escape(domain)}</text>

  <line x1="8" y1="{H - 2}" x2="{W - 8}" y2="{H - 2}" stroke="#21262d" stroke-width="1"/>
</svg>"""
        with open(filename, "w", encoding="utf-8") as f:
            f.write(svg)
    print("Generated upclose-climacore.svg, upclose-monever.svg, and upclose-pantrypal.svg")


def build_expedition_log_svg(days, total_contributions, current_streak, longest_streak):
    W, H = 820, 212
    # Take last 26 full/partial weeks (up to 26 * 7 = 182 days, aligned by weekday Sun..Sat)
    last_182 = days[-182:] if len(days) >= 182 else days
    # Group into columns of 7 days starting from Sunday of the first week in slice
    weeks = []
    current_week = [0] * 7
    started = False
    for dt_str, lvl, _ in last_182:
        dt = datetime.strptime(dt_str, "%Y-%m-%d")
        # Python weekday(): Mon=0..Sun=6 -> convert to Sun=0..Sat=6
        dow = (dt.weekday() + 1) % 7
        if dow == 0 and started:
            weeks.append(current_week)
            current_week = [0] * 7
        current_week[dow] = lvl
        started = True
    if started:
        weeks.append(current_week)
    weeks = weeks[-26:]

    palette = {
        0: "#e8e1d0",
        1: "#b8d2af",
        2: "#7eb37d",
        3: "#468854",
        4: "#1f5934",
    }

    cell_size = 13.0
    gap = 4.0
    grid_x0 = 38.0
    grid_y0 = 64.0
    cells_svg = []
    for col_idx, week in enumerate(weeks):
        for row_idx, lvl in enumerate(week):
            x = grid_x0 + col_idx * (cell_size + gap)
            y = grid_y0 + row_idx * (cell_size + gap)
            fill = palette.get(lvl, palette[0])
            cells_svg.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_size}" height="{cell_size}" rx="2.5" fill="{fill}"/>'
            )

    day_unit = "day" if current_streak == 1 else "days"
    long_unit = "day" if longest_streak == 1 else "days"

    svg = f"""<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <pattern id="expGrid" width="22" height="22" patternUnits="userSpaceOnUse">
      <path d="M 22 0 L 0 0 0 22" fill="none" stroke="#ebe2ce" stroke-width="0.9"/>
    </pattern>
  </defs>
  <style>
    .eyebrow {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 11px; font-weight: 700; letter-spacing: 2px; fill: #b84333; }}
    .stat-lbl {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 9.5px; font-weight: 700; letter-spacing: 1.2px; fill: #78716c; }}
    .stat-val {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 18px; font-weight: 800; fill: #1c1917; }}
  </style>

  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="#fbf7ee" stroke="#dfd4bc" stroke-width="1"/>
  <rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="11.5" fill="url(#expGrid)"/>

{compass_rose_svg(776, 36)}

  <text x="38" y="40" class="eyebrow">◆  EXPEDITION LOG  ·  26 WEEKS</text>

  <!-- 26-Week Contribution Heatmap -->
  <g>
    {chr(10).join("    " + c for c in cells_svg)}
  </g>

  <!-- Right Side Expedition Metrics -->
  <g transform="translate(532, 68)">
    <text x="0" y="0" class="stat-lbl">DAYS TRAVELLING</text>
    <text x="0" y="21" class="stat-val">{current_streak} {day_unit}</text>

    <text x="0" y="50" class="stat-lbl">LONGEST JOURNEY</text>
    <text x="0" y="71" class="stat-val">{longest_streak} {long_unit}</text>

    <text x="0" y="100" class="stat-lbl">STEPS THIS YEAR</text>
    <text x="0" y="121" class="stat-val">{total_contributions:,}</text>
  </g>
</svg>"""
    with open("expedition-log.svg", "w", encoding="utf-8") as f:
        f.write(svg)
    print("Generated expedition-log.svg")


def update_daily_quote():
    quotes_path = os.path.join(os.path.dirname(__file__), "quotes.json")
    if not os.path.exists(quotes_path):
        print("quotes.json not found, skipping quote update.")
        return

    with open(quotes_path, "r", encoding="utf-8") as f:
        quotes = json.load(f)
    if not quotes:
        return

    now = datetime.now(IST)
    day_of_year = now.timetuple().tm_yday
    quote_index = (day_of_year + now.year) % len(quotes)
    todays_quote = quotes[quote_index].strip('“”"')
    lines = textwrap.wrap(todays_quote, width=66)

    line_height = 25
    card_height = max(144, 90 + len(lines) * line_height)

    line_spans = []
    start_y = 76
    for i, line in enumerate(lines):
        y_pos = start_y + (i * line_height)
        line_spans.append(f'  <text x="58" y="{y_pos}" class="quote-body">{escape(line)}</text>')

    svg_content = f"""<svg width="820" height="{card_height}" viewBox="0 0 820 {card_height}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    .eyebrow {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 11px; font-weight: 700; letter-spacing: 1.8px; fill: #3fb950; }}
    .quote-mark {{ font-family: Georgia, serif; font-size: 46px; font-weight: 900; fill: #3fb950; fill-opacity: 0.7; }}
    .quote-body {{ font-family: Georgia, "Times New Roman", serif; font-size: 16.5px; font-style: italic; fill: #f0f6fc; }}
    .author-tag {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11.5px; font-weight: 600; fill: #8b949e; }}
  </style>

  <rect x="0.6" y="0.6" width="818.8" height="{card_height - 1.2}" rx="12" fill="#0d1117" stroke="#d4af37" stroke-opacity="0.7" stroke-width="1.2"/>
  <text x="34" y="36" class="eyebrow">◆  FIELD NOTE  ·  DAILY REFLECTION</text>
  <text x="28" y="84" class="quote-mark">“</text>
{chr(10).join(line_spans)}
  <text x="786" y="{card_height - 18}" text-anchor="end" class="author-tag">✦ Hero Harshit</text>
</svg>"""

    with open("quote.svg", "w", encoding="utf-8") as f:
        f.write(svg_content)
    print(f"Generated quote.svg (Quote #{quote_index + 1})")


def build_trophies_svg(repos, all_time_contributions, longest_streak, active_days):
    W, H = 820, 148
    non_fork = [r for r in repos if not r.get("fork")]
    repo_count = len(non_fork)
    lang_count = len({r.get("language") for r in non_fork if r.get("language")})

    cards = [
        {
            "title": "Commits Titan",
            "rank": "RANK S",
            "sub": f"{all_time_contributions:,} Contributions",
            "color": "#38bdf8",
            "icon": (
                '<path d="M-7,-8 L7,-8 L7,-2 C7,2.2 3.8,5 0,5 C-3.8,5 -7,2.2 -7,-2 Z" fill="none" stroke="#38bdf8" stroke-width="1.8"/>'
                '<path d="M-7,-6 L-10,-6 L-10,-2.5 C-10,-0.5 -8.5,0.5 -7,0.5 M7,-6 L10,-6 L10,-2.5 C10,-0.5 8.5,0.5 7,0.5" fill="none" stroke="#38bdf8" stroke-width="1.6"/>'
                '<line x1="0" y1="5" x2="0" y2="9" stroke="#38bdf8" stroke-width="1.8"/>'
                '<line x1="-5" y1="9" x2="5" y2="9" stroke="#38bdf8" stroke-width="1.8" stroke-linecap="round"/>'
            ),
        },
        {
            "title": "Streak Master",
            "rank": "RANK AAA",
            "sub": f"{longest_streak} Days Streak",
            "color": "#f59e0b",
            "icon": (
                '<path d="M0,-10 C4,-5 7,-1 7,3.5 C7,7.4 3.9,10 0,10 C-3.9,10 -7,7.4 -7,3.5 C-7,-1 -4,-5 0,-10 Z" fill="#f59e0b"/>'
                '<circle cx="-1.5" cy="4.2" r="2.2" fill="#0d1117"/>'
            ),
        },
        {
            "title": "Repo Creator",
            "rank": "RANK A",
            "sub": f"{repo_count} Repositories",
            "color": "#a855f7",
            "icon": (
                '<path d="M-9,-7 L-2,-7 L0,-4.5 L9,-4.5 L9,7 L-9,7 Z" fill="none" stroke="#a855f7" stroke-width="1.8" stroke-linejoin="round"/>'
            ),
        },
        {
            "title": "Continuous Dev",
            "rank": "RANK A",
            "sub": f"{active_days} Active Days",
            "color": "#10b981",
            "icon": (
                '<polygon points="0,-9 8,-4.5 8,4.5 0,9 -8,4.5 -8,-4.5" fill="none" stroke="#10b981" stroke-width="1.8" stroke-linejoin="round"/>'
                '<circle cx="0" cy="0" r="3" fill="#10b981"/>'
            ),
        },
        {
            "title": "Multi-Stack",
            "rank": "RANK A+",
            "sub": f"{lang_count}+ Languages",
            "color": "#f43f5e",
            "icon": (
                '<polygon points="0,-9 7.5,-4.5 7.5,2.5 0,7 -7.5,2.5 -7.5,-4.5" fill="none" stroke="#f43f5e" stroke-width="1.7" stroke-linejoin="round"/>'
                '<polyline points="-4.5,-1.5 0,2 4.5,-1.5" fill="none" stroke="#f43f5e" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'
            ),
        },
    ]

    card_w = 154
    gap = 12.5
    card_svgs = []
    for idx, c in enumerate(cards):
        x = idx * (card_w + gap)
        cx = x + card_w / 2.0
        col = c["color"]
        card_svgs.append(
            f'<g>\n'
            f'  <rect x="{x + 0.6:.1f}" y="0.6" width="{card_w - 1.2}" height="{H - 1.2}" rx="10" fill="#0d1117" stroke="#d4af37" stroke-opacity="0.7" stroke-width="1.2"/>\n'
            f'  <circle cx="{cx:.1f}" cy="44" r="24" fill="{col}" fill-opacity="0.10" stroke="{col}" stroke-width="1.8"/>\n'
            f'  <g transform="translate({cx:.1f}, 44)">{c["icon"]}</g>\n'
            f'  <text x="{cx:.1f}" y="89" text-anchor="middle" class="t-title">{escape(c["title"])}</text>\n'
            f'  <text x="{cx:.1f}" y="109" text-anchor="middle" class="t-rank">{escape(c["rank"])}</text>\n'
            f'  <text x="{cx:.1f}" y="128" text-anchor="middle" class="t-sub">{escape(c["sub"])}</text>\n'
            f'</g>'
        )

    svg = f"""<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    .t-title {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 13px; font-weight: 700; fill: #f0f6fc; }}
    .t-rank {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 11.5px; font-weight: 800; fill: #f5b942; letter-spacing: 0.4px; }}
    .t-sub {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 11px; font-weight: 500; fill: #8b949e; }}
  </style>
  {chr(10).join("  " + s for s in card_svgs)}
</svg>"""
    with open("trophies.svg", "w", encoding="utf-8") as f:
        f.write(svg)
    print("Generated trophies.svg")


def build_tech_stack_svg():
    items = [
        ("PYTHON", "#3776AB"),
        ("TYPESCRIPT", "#3178C6"),
        ("JAVASCRIPT", "#F7DF1E"),
        ("HTML5", "#E34F26"),
        ("CSS3", "#1572B6"),
        ("POWERSHELL", "#5391FE"),
        ("REACT", "#61DAFB"),
        ("NEXT.JS", "#ffffff"),
        ("NODE.JS", "#5FA04E"),
        ("EXPRESS.JS", "#ffffff"),
        ("FASTAPI", "#009688"),
        ("FLASK", "#ffffff"),
        ("TAILWIND CSS", "#38B2AC"),
        ("BOOTSTRAP", "#7952B3"),
        ("VITE", "#646CFF"),
        ("STREAMLIT", "#FF4B4B"),
        ("PYTORCH", "#EE4C2C"),
        ("TENSORFLOW", "#FF6F00"),
        ("SCIKIT-LEARN", "#F7931E"),
        ("PANDAS", "#ffffff"),
        ("NUMPY", "#4DABCF"),
        ("MONGODB", "#47A248"),
        ("MYSQL", "#4479A1"),
        ("SUPABASE", "#3ECF8E"),
        ("SQLITE", "#0090FF"),
        ("DOCKER", "#2496ED"),
        ("PYTEST", "#0A9EDC"),
        ("PLAYWRIGHT", "#2EAD33"),
        ("AWS", "#FF9900"),
        ("VERCEL", "#ffffff"),
        ("RENDER", "#46E3B7"),
        ("GIT", "#F05032"),
        ("GITHUB", "#ffffff"),
        ("POSTMAN", "#FF6C37"),
        ("FIGMA", "#F24E1E"),
        ("NOTION", "#ffffff"),
        ("CANVA", "#00C4CC"),
    ]

    icons_path = os.path.join(os.path.dirname(__file__), "icons.json")
    icons_map = {}
    if os.path.exists(icons_path):
        with open(icons_path, "r", encoding="utf-8") as f:
            icons_map = json.load(f)

    W = 820
    PAD_X = 6
    GAP_X = 8
    GAP_Y = 8
    PILL_H = 32

    # Measure pill widths with generous padding for icon + uppercase label
    pills = []
    for name, color in items:
        pw = max(78, int(len(name) * 8.4 + 40))
        pills.append((name, color, pw))

    rows = []
    cur_row = []
    cur_w = 0
    max_row_w = W - PAD_X * 2
    for p in pills:
        pw = p[2]
        needed = pw if not cur_row else cur_w + GAP_X + pw
        if needed > max_row_w and cur_row:
            rows.append((cur_row, cur_w))
            cur_row = [p]
            cur_w = pw
        else:
            cur_row.append(p)
            cur_w = needed
    if cur_row:
        rows.append((cur_row, cur_w))

    H = len(rows) * PILL_H + (len(rows) - 1) * GAP_Y + 8

    pill_svgs = []
    for r_idx, (row, row_w) in enumerate(rows):
        x = (W - row_w) / 2.0
        y = 4 + r_idx * (PILL_H + GAP_Y)
        for name, color, pw in row:
            path_d = icons_map.get(name, "")
            icon_markup = (
                f'<g transform="translate(10, 8.2) scale(0.65)"><path d="{path_d}" fill="{color}"/></g>'
                if path_d
                else f'<circle cx="16" cy="{PILL_H / 2.0:.1f}" r="4" fill="{color}"/>'
            )
            pill_svgs.append(
                f'<g transform="translate({x:.1f}, {y:.1f})">\n'
                f'  <rect x="0.5" y="0.5" width="{pw - 1}" height="{PILL_H - 1}" rx="6" fill="#0d1117" stroke="#f0f6fc" stroke-opacity="0.45" stroke-width="1"/>\n'
                f'  {icon_markup}\n'
                f'  <text x="32" y="20" class="ts-lbl">{escape(name)}</text>\n'
                f'</g>'
            )
            x += pw + GAP_X

    svg = f"""<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    .ts-lbl {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 10.5px; font-weight: 700; letter-spacing: 0.9px; fill: #f0f6fc; }}
  </style>
  {chr(10).join("  " + s for s in pill_svgs)}
</svg>"""
    with open("tech-stack.svg", "w", encoding="utf-8") as f:
        f.write(svg)
    print("Generated tech-stack.svg")


def build_social_badges():
    socials = [
        (
            "social-linkedin.svg",
            "LINKEDIN",
            128,
            '<g transform="translate(22, 19) scale(0.72)">'
            '<path d="M-9,-9 L9,-9 C10.1,-9 11,-8.1 11,-7 L11,9 C11,10.1 10.1,11 9,11 L-9,11 C-10.1,11 -11,10.1 -11,9 L-11,-7 C-11,-8.1 -10.1,-9 -9,-9 Z" fill="#0A66C2"/>'
            '<rect x="-7" y="-2" width="2.8" height="9" fill="#ffffff"/>'
            '<circle cx="-5.6" cy="-5.2" r="1.6" fill="#ffffff"/>'
            '<path d="M-1.5,-2 L1.2,-2 L1.2,-0.7 C1.8,-1.6 3,-2.2 4.5,-2.2 C7.2,-2.2 8.2,-0.4 8.2,2.4 L8.2,7 L5.4,7 L5.4,2.8 C5.4,1.3 4.8,0.4 3.5,0.4 C2.1,0.4 1.3,1.3 1.3,2.8 L1.3,7 L-1.5,7 Z" fill="#ffffff"/>'
            '</g>',
        ),
        (
            "social-leetcode.svg",
            "LEETCODE",
            132,
            '<g transform="translate(22, 19) scale(0.75)" fill="none" stroke="#FFA116" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M2,-9 L-7,0 L2,9 C4.2,10.8 7.5,9.5 8.8,7.2"/>'
            '<path d="M-2.5,-4.5 L5.5,-9.5"/>'
            '<line x1="-1" y1="1.5" x2="9" y2="1.5"/>'
            '</g>',
        ),
        (
            "social-codechef.svg",
            "CODECHEF",
            136,
            '<g transform="translate(22, 19) scale(0.75)" fill="none" stroke="#f0f6fc" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M-6,1 C-8.5,1 -9.5,-1.5 -8,-3.5 C-6.5,-5.2 -4,-4.5 -3.5,-6.5 C-2.5,-9 2.5,-9 3.5,-6.5 C4,-4.5 6.5,-5.2 8,-3.5 C9.5,-1.5 8.5,1 6,1 L6,7 L-6,7 Z"/>'
            '<line x1="-6" y1="4" x2="6" y2="4"/>'
            '</g>',
        ),
        (
            "social-email.svg",
            "EMAIL",
            106,
            '<g transform="translate(22, 19) scale(0.75)">'
            '<rect x="-10" y="-7.5" width="20" height="15" rx="2.5" fill="none" stroke="#EA4335" stroke-width="2.1"/>'
            '<polyline points="-9.5,-6.5 0,1.5 9.5,-6.5" fill="none" stroke="#EA4335" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'
            '</g>',
        ),
    ]

    H = 38
    for filename, label, w, icon in socials:
        svg = f"""<svg width="{w}" height="{H}" viewBox="0 0 {w} {H}" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    .lbl {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Ubuntu, sans-serif; font-size: 11.5px; font-weight: 700; letter-spacing: 1.2px; fill: #f0f6fc; }}
  </style>
  <rect x="0.6" y="0.6" width="{w - 1.2}" height="{H - 1.2}" rx="8" fill="#0d1117" stroke="#d4af37" stroke-opacity="0.7" stroke-width="1.2"/>
  {icon}
  <text x="40" y="23" class="lbl">{label}</text>
</svg>"""
        with open(filename, "w", encoding="utf-8") as f:
            f.write(svg)
    print("Generated social badges")


def main():
    user, repos = fetch_profile_and_repos()
    avatar_uri = fetch_avatar_data_uri(user.get("avatar_url", ""))
    all_time_contributions, current_streak, longest_streak, active_days = fetch_contributions(user.get("created_at", ""))

    print(
        f"GitHub Sync -> Followers: {user.get('followers')}, "
        f"Non-fork repos: {len([r for r in repos if not r.get('fork')])}, "
        f"Streak: {current_streak}d (longest {longest_streak}d), "
        f"All-time total: {all_time_contributions}, Active days: {active_days}"
    )

    build_cartographer_svg(user, repos, avatar_uri)
    build_upclose_cards(repos)
    build_trophies_svg(repos, all_time_contributions, longest_streak, active_days)
    build_tech_stack_svg()
    build_social_badges()


if __name__ == "__main__":
    main()
