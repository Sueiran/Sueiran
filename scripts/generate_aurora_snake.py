#!/usr/bin/env python3
"""Generate a custom pixel-art Aurora Run contribution snake SVG for GitHub Profile README.

Zero external dependencies (Python 3 stdlib only) so it runs cleanly in GitHub Actions.
"""

import argparse
import base64
import datetime
import json
import os
import sys
import urllib.request

# 5x7 crisp pixel bitmap font for cross-platform retro pixel titles
PIXEL_FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "a": ["00000", "00000", "01110", "00001", "01111", "10001", "01111"],
    "n": ["00000", "00000", "11110", "10001", "10001", "10001", "10001"],
    "o": ["00000", "00000", "01110", "10001", "10001", "10001", "01110"],
    "r": ["00000", "00000", "10110", "11001", "10000", "10000", "10000"],
    "u": ["00000", "00000", "10001", "10001", "10001", "10011", "01101"],
    " ": ["000", "000", "000", "000", "000", "000", "000"],
}

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def pixel_text_path(text: str, x: float, y: float, px: float, gap: float = 1.2) -> str:
    cmds = []
    cur_x = x
    for ch in text:
        glyph = PIXEL_FONT.get(ch, PIXEL_FONT[" "])
        w = len(glyph[0])
        for row_idx, row in enumerate(glyph):
            col_idx = 0
            while col_idx < w:
                if row[col_idx] == "1":
                    start = col_idx
                    while col_idx < w and row[col_idx] == "1":
                        col_idx += 1
                    run_w = (col_idx - start) * px
                    rx = cur_x + start * px
                    ry = y + row_idx * px
                    cmds.append(f"M{rx:.1f},{ry:.1f}h{run_w:.1f}v{px:.1f}h{-run_w:.1f}z")
                else:
                    col_idx += 1
        cur_x += (w + gap) * px
    return "".join(cmds)


def fetch_contributions(username: str, token: str) -> dict:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                color
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "aurora-run-snake-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def compute_level(count: int, max_count: int) -> int:
    if count <= 0:
        return 0
    if max_count <= 4:
        return min(4, count)
    ratio = count / max_count
    if ratio <= 0.25:
        return 1
    if ratio <= 0.50:
        return 2
    if ratio <= 0.75:
        return 3
    return 4


def manhattan_steps(a: tuple[int, int], b: tuple[int, int]) -> list[tuple[int, int]]:
    """Return step-by-step orthogonal path from a (exclusive) to b (inclusive)."""
    x, y = a
    tx, ty = b
    steps = []
    # Move horizontally then vertically (or vice versa alternately for variety)
    while x != tx:
        x += 1 if tx > x else -1
        steps.append((x, y))
    while y != ty:
        y += 1 if ty > y else -1
        steps.append((x, y))
    return steps


def build_snake_path(active_cells: list[tuple[int, int]], cols: int, rows: int) -> list[tuple[int, int]]:
    """Build a smooth snake path visiting all active cells and looping gracefully."""
    if not active_cells:
        # Fallback patrol across the grid if 0 contributions
        path = [(0, 3)]
        for c in range(1, cols):
            path.append((c, 3 + (1 if (c // 6) % 2 == 0 else -1) * (1 if c % 3 == 0 else 0)))
        return path

    # Sort roughly left-to-right with nearest-neighbor greedy ordering
    remaining = set(active_cells)
    start_cell = min(remaining, key=lambda p: (p[0], p[1]))
    # Entry point from left edge near first active cell
    entry = (max(0, start_cell[0] - 4), start_cell[1])
    path = [entry]
    cur = entry

    while remaining:
        # Prefer nearby cells, slight bias towards left-to-right flow
        nxt = min(
            remaining,
            key=lambda p: abs(p[0] - cur[0]) * 1.15 + abs(p[1] - cur[1]) + (0.08 * p[0]),
        )
        steps = manhattan_steps(cur, nxt)
        path.extend(steps)
        cur = nxt
        for s in steps:
            remaining.discard(s)
        remaining.discard(cur)

    # Smooth exit sweep to the right edge so the tail clears
    exit_pt = (min(cols - 1, cur[0] + 5), cur[1])
    path.extend(manhattan_steps(cur, exit_pt))

    # If path is very long (> 260 steps), subsample empty stretches while keeping all active cells
    if len(path) > 260:
        active_set = set(active_cells)
        trimmed = [path[0]]
        for i in range(1, len(path) - 1):
            if path[i] in active_set or i % 2 == 0:
                trimmed.append(path[i])
        trimmed.append(path[-1])
        path = trimmed

    return path


def generate_svg(calendar: dict, header_jpg_path: str, output_path: str) -> None:
    total_contributions = calendar["totalContributions"]
    weeks = calendar["weeks"][-53:]  # Keep up to 53 weeks
    cols = len(weeks)
    rows = 7

    counts = {}
    all_counts = []
    active_cells = []
    month_positions = []
    seen_months = set()

    for c, week in enumerate(weeks):
        days = week["contributionDays"]
        if days:
            dt = datetime.date.fromisoformat(days[0]["date"])
            m_key = (dt.year, dt.month)
            if m_key not in seen_months:
                seen_months.add(m_key)
                if not month_positions or (c - month_positions[-1][0]) >= 3:
                    month_positions.append((c, MONTH_NAMES[dt.month - 1]))
        for r, day in enumerate(days):
            cnt = day["contributionCount"]
            counts[(c, r)] = cnt
            if cnt > 0:
                all_counts.append(cnt)
                active_cells.append((c, r))

    max_count = max(all_counts) if all_counts else 1
    active_days = len(active_cells)
    total_days = sum(len(w["contributionDays"]) for w in weeks)

    # Encode header artwork
    header_uri = ""
    if os.path.exists(header_jpg_path):
        with open(header_jpg_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        header_uri = f"data:image/jpeg;base64,{b64}"

    # Layout constants
    W, H = 960, 412
    HEADER_H = 168
    CELL = 13
    GAP = 4
    STEP = CELL + GAP  # 17px
    GRID_W = cols * STEP - GAP
    X0 = (W - GRID_W) / 2.0
    Y0 = 206.0

    # Aurora contribution palette: (outer fill, inner pixel highlight)
    LEVEL_COLORS = {
        0: ("#111c33", "#172542"),
        1: ("#0e7490", "#22d3ee"),
        2: ("#06b6d4", "#67e8f9"),
        3: ("#8b5cf6", "#c4b5fd"),
        4: ("#f59e0b", "#fde68a"),
    }

    # Build snake path
    path = build_snake_path(active_cells, cols, rows)
    n_steps = len(path)
    duration = max(12.0, min(26.0, n_steps * 0.14))

    # Map each active cell to the first step index when the snake head eats it
    eaten_step = {}
    active_set = set(active_cells)
    for idx, pt in enumerate(path):
        if pt in active_set and pt not in eaten_step:
            eaten_step[pt] = idx

    # Build CSS keyframes for snake segments (head + 7 body + 2 spark tail)
    seg_styles = []
    seg_count = 10
    for seg in range(seg_count):
        kf_lines = []
        for idx in range(n_steps):
            pct = (idx / max(1, n_steps - 1)) * 100.0
            p_idx = max(0, idx - seg)
            cx, cy = path[p_idx]
            tx = X0 + cx * STEP
            ty = Y0 + cy * STEP
            op = 0.0 if idx < seg else 1.0
            kf_lines.append(f"{pct:.2f}%{{transform:translate({tx:.1f}px,{ty:.1f}px);opacity:{op};}}")
        seg_styles.append(f"@keyframes snk{seg}{{{''.join(kf_lines)}}}")
        seg_styles.append(f".snk{seg}{{animation:snk{seg} {duration:.2f}s steps(1,end) infinite;}}")

    # Build CSS keyframes for eaten cells so they dim when eaten and restore on loop reset
    eaten_styles = []
    for (c, r), step_idx in eaten_step.items():
        pct = (step_idx / max(1, n_steps - 1)) * 100.0
        pct_after = min(99.5, pct + 0.4)
        cls = f"ec_{c}_{r}"
        eaten_styles.append(
            f"@keyframes k_{cls}{{0%,{pct:.2f}%{{opacity:1;}}{pct_after:.2f}%,96%{{opacity:0.14;}}100%{{opacity:1;}}}}"
            f".{cls}{{animation:k_{cls} {duration:.2f}s linear infinite;}}"
        )

    # Render grid cells
    grid_svg = []
    for c in range(cols):
        for r in range(rows):
            cnt = counts.get((c, r), 0)
            lvl = compute_level(cnt, max_count)
            x = X0 + c * STEP
            y = Y0 + r * STEP
            # Base empty cell always visible underneath
            grid_svg.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{CELL}" height="{CELL}" rx="2.5" fill="#111c33" stroke="#192847" stroke-width="0.8"/>'
            )
            if lvl > 0:
                outer, inner = LEVEL_COLORS[lvl]
                cls = f"ec_{c}_{r}" if (c, r) in eaten_step else ""
                cls_attr = f' class="{cls}"' if cls else ""
                glow_attr = ' filter="url(#cell-glow)"' if lvl >= 3 else ""
                grid_svg.append(
                    f'<g{cls_attr}{glow_attr}>'
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{CELL}" height="{CELL}" rx="2.5" fill="{outer}"/>'
                    f'<rect x="{x+2.5:.1f}" y="{y+2.5:.1f}" width="{CELL-5}" height="{CELL-5}" rx="1.2" fill="{inner}" opacity="0.85"/>'
                    f'</g>'
                )

    # Render month labels
    months_svg = []
    for c, label in month_positions:
        mx = X0 + c * STEP
        months_svg.append(
            f'<text x="{mx:.1f}" y="{Y0 - 10:.1f}" class="mono" font-size="11.5" fill="#64748b">{label}</text>'
        )

    # Render snake segments (from tail to head so head draws on top)
    body_colors = [
        ("#67e8f9", "#ecfeff"),  # head (special)
        ("#22d3ee", "#a5f3fc"),
        ("#06b6d4", "#67e8f9"),
        ("#0891b2", "#22d3ee"),
        ("#38bdf8", "#7dd3fc"),
        ("#6366f1", "#a5b4fc"),
        ("#8b5cf6", "#c4b5fd"),
        ("#7c3aed", "#a78bfa"),
        ("#a855f7", "#d8b4fe"),  # spark 1
        ("#c084fc", "#f5d0fe"),  # spark 2
    ]
    snake_svg = []
    for seg in range(seg_count - 1, -1, -1):
        outer, inner = body_colors[seg]
        if seg == 0:
            # Cute glowing pixel dragon/snake head
            snake_svg.append(
                f'<g class="snk0" filter="url(#snake-glow)">'
                f'<rect x="-1" y="-1" width="15" height="15" rx="3.5" fill="#22d3ee"/>'
                f'<rect x="1" y="1" width="11" height="11" rx="2.5" fill="#ecfeff"/>'
                f'<rect x="7" y="3" width="2.5" height="2.5" fill="#0f172a"/>'
                f'<rect x="7" y="7.5" width="2.5" height="2.5" fill="#0f172a"/>'
                f'<rect x="13" y="5.5" width="3" height="2" fill="#f472b6"/>'
                f'</g>'
            )
        elif seg >= 8:
            # Trailing purple pixel sparks
            sz = 6 if seg == 8 else 4
            off = (CELL - sz) / 2.0
            snake_svg.append(
                f'<g class="snk{seg}">'
                f'<rect x="{off:.1f}" y="{off:.1f}" width="{sz}" height="{sz}" rx="1.5" fill="{outer}" opacity="0.85"/>'
                f'</g>'
            )
        else:
            inset = 0.5 + seg * 0.35
            sz = max(5.0, CELL - inset * 2)
            snake_svg.append(
                f'<g class="snk{seg}">'
                f'<rect x="{inset:.1f}" y="{inset:.1f}" width="{sz:.1f}" height="{sz:.1f}" rx="2.5" fill="{outer}"/>'
                f'<rect x="{inset+2:.1f}" y="{inset+2:.1f}" width="{max(2.0, sz-4):.1f}" height="{max(2.0, sz-4):.1f}" rx="1" fill="{inner}" opacity="0.8"/>'
                f'</g>'
            )

    # Bottom segmented progress bar (36 segments)
    bar_segs = 36
    filled_segs = max(1, min(bar_segs, round((active_days / max(1, total_days)) * bar_segs)))
    bar_svg = []
    bx0 = 205.0
    by = 364.0
    for i in range(bar_segs):
        bx = bx0 + i * 11
        if i < filled_segs:
            t = i / max(1, filled_segs - 1) if filled_segs > 1 else 0.5
            # Gradient from aurora purple (#8b5cf6) to cyan (#22d3ee) to mint (#34d399)
            if t < 0.5:
                fill = "#8b5cf6" if t < 0.25 else "#38bdf8"
            else:
                fill = "#22d3ee" if t < 0.8 else "#34d399"
        else:
            fill = "#15223d"
        bar_svg.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="8" height="10" rx="2" fill="{fill}"/>')

    # Legend (Less [][][][][] More)
    legend_svg = []
    lx0 = 788.0
    for lvl in range(5):
        outer, inner = LEVEL_COLORS[lvl]
        lx = lx0 + lvl * 17
        legend_svg.append(f'<rect x="{lx:.1f}" y="{by-1:.1f}" width="12" height="12" rx="2.5" fill="{outer}"/>')
        if lvl > 0:
            legend_svg.append(f'<rect x="{lx+2.5:.1f}" y="{by+1.5:.1f}" width="7" height="7" rx="1" fill="{inner}" opacity="0.8"/>')

    # Pixel title "Aurora Run"
    title_d = pixel_text_path("Aurora Run", 34, 52, px=4.8, gap=1.2)
    title_shadow_d = pixel_text_path("Aurora Run", 36, 54.5, px=4.8, gap=1.2)

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Aurora Run — {total_contributions} GitHub contributions in the last year">
  <defs>
    <clipPath id="card-clip">
      <rect x="0" y="0" width="{W}" height="{H}" rx="16" ry="16"/>
    </clipPath>
    <clipPath id="hdr-clip">
      <rect x="0" y="0" width="{W}" height="{HEADER_H}"/>
    </clipPath>
    <linearGradient id="hdr-fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#070d20" stop-opacity="0.86"/>
      <stop offset="44%" stop-color="#081026" stop-opacity="0.45"/>
      <stop offset="72%" stop-color="#081026" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#081026" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="hdr-bottom" x1="0" y1="0" x2="0" y2="1">
      <stop offset="65%" stop-color="#091022" stop-opacity="0"/>
      <stop offset="100%" stop-color="#091022" stop-opacity="1"/>
    </linearGradient>
    <linearGradient id="aurora-txt" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="55%" stop-color="#bae6fd"/>
      <stop offset="100%" stop-color="#5eead4"/>
    </linearGradient>
    <filter id="snake-glow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="2.8" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <filter id="cell-glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="2" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <style>
      .mono {{ font-family: ui-monospace, 'SFMono-Regular', Menlo, Monaco, Consolas, monospace; }}
      {"".join(seg_styles)}
      {"".join(eaten_styles)}
    </style>
  </defs>

  <g clip-path="url(#card-clip)">
    <!-- Dark aurora card background -->
    <rect x="0" y="0" width="{W}" height="{H}" fill="#091022"/>

    <!-- Top pixel-art dragon & lighthouse header -->
    <g clip-path="url(#hdr-clip)">
      <image href="{header_uri}" x="0" y="0" width="{W}" height="{HEADER_H}" preserveAspectRatio="xMidYMid slice"/>
      <rect x="0" y="0" width="{W}" height="{HEADER_H}" fill="url(#hdr-fade)"/>
      <rect x="0" y="0" width="{W}" height="{HEADER_H}" fill="url(#hdr-bottom)"/>
    </g>

    <!-- Header Typography -->
    <text x="34" y="34" class="mono" font-size="13" font-weight="700" fill="#5eead4" letter-spacing="1.2">&gt; GITHUB ACTIVITY</text>
    <path d="{title_shadow_d}" fill="#020817" opacity="0.85"/>
    <path d="{title_d}" fill="url(#aurora-txt)"/>
    <text x="34" y="122" class="mono" font-size="14.5" fill="#cbd5e1">{total_contributions} contributions in the last year</text>

    <!-- Month Labels -->
    {"".join(months_svg)}

    <!-- Contribution Grid -->
    {"".join(grid_svg)}

    <!-- Animated Aurora Snake -->
    {"".join(snake_svg)}

    <!-- Bottom Status Bar -->
    <!-- Pixel amber gem / chest icon -->
    <g transform="translate(32, 360)">
      <rect x="0" y="0" width="18" height="18" rx="4" fill="#f59e0b"/>
      <rect x="3" y="3" width="12" height="12" rx="2" fill="#fde68a"/>
      <rect x="7" y="7" width="4" height="4" fill="#d97706"/>
    </g>
    <text x="60" y="374" class="mono" font-size="14" font-weight="700" fill="#f8fafc">
      {active_days} <tspan fill="#64748b" font-weight="500">/ {total_days} DAYS</tspan>
    </text>

    <!-- Progress Bar -->
    {"".join(bar_svg)}

    <!-- Legend -->
    <text x="748" y="373" class="mono" font-size="12" fill="#64748b">Less</text>
    {"".join(legend_svg)}
    <text x="880" y="373" class="mono" font-size="12" fill="#64748b">More</text>

    <!-- Subtle Card Border -->
    <rect x="0.75" y="0.75" width="{W-1.5}" height="{H-1.5}" rx="15.5" ry="15.5" fill="none" stroke="#38bdf8" stroke-opacity="0.24" stroke-width="1.5"/>
  </g>
</svg>'''

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Generated {output_path} ({len(svg)//1024} KB, {total_contributions} contributions, {active_days} active days, {n_steps} snake steps)")


def main():
    parser = argparse.ArgumentParser(description="Generate Aurora Run GitHub contribution snake SVG")
    parser.add_argument("--user", default=os.environ.get("GITHUB_USER", "Sueiran"))
    parser.add_argument("--input", default="", help="Optional local GraphQL JSON file")
    parser.add_argument("--header", default="assets/dragon-header.jpg")
    parser.add_argument("--output", default="assets/aurora-snake.svg")
    args = parser.parse_args()

    if args.input:
        with open(args.input, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            sys.exit("Error: GITHUB_TOKEN environment variable is required when --input is not provided.")
        data = fetch_contributions(args.user, token)

    calendar = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    generate_svg(calendar, args.header, args.output)


if __name__ == "__main__":
    main()
