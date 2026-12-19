#!/usr/bin/env python3
"""Generate minimalist Tokyo Night GitHub profile stat SVGs (dark & light, EN & ES).

Uses only the Python standard library so it runs fast in GitHub Actions with
zero external dependencies. Never inspects or prints private repository names:
private activity is counted solely through GitHub's aggregate contribution API.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

GRAPHQL_URL = "https://api.github.com/graphql"
FONT_FAMILY = (
    "'JetBrainsMono Nerd Font', 'JetBrains Mono', ui-monospace, "
    "SFMono-Regular, Menlo, Monaco, Consolas, monospace"
)

CARD_WIDTH = 420
CARD_HEIGHT = 188

THEMES: dict[str, dict[str, Any]] = {
    "dark": {
        "bg": "#1a1b26",
        "border": "#292e42",
        "divider": "#24283b",
        "track": "#24283b",
        "text": "#c0caf5",
        "label": "#a9b1d6",
        "muted": "#6c76a3",
        "prompt": "#9ece6a",
        "title": "#7aa2f7",
        "accents": ["#7aa2f7", "#bb9af7", "#7dcfff", "#9ece6a", "#e0af68", "#f7768e"],
    },
    "light": {
        "bg": "#f7f8fc",
        "border": "#d5d9e8",
        "divider": "#e4e7f2",
        "track": "#e4e7f2",
        "text": "#343b58",
        "label": "#4c5577",
        "muted": "#6c78a6",
        "prompt": "#587539",
        "title": "#3760bf",
        "accents": ["#3760bf", "#9854f1", "#007197", "#587539", "#8c6c3e", "#f52a65"],
    },
}

LOCALES: dict[str, dict[str, str]] = {
    "en": {
        "stats_title": "~/stats",
        "langs_title": "~/languages",
        "since": "since",
        "public_repos_tag": "public repos",
        "contributions": "Contributions",
        "commits": "Commits",
        "pull_requests": "Pull Requests",
        "contributed_to": "Contributed To",
        "public_repos": "Public Repos",
        "no_langs": "No language data yet",
    },
    "es": {
        "stats_title": "~/estadisticas",
        "langs_title": "~/lenguajes",
        "since": "desde",
        "public_repos_tag": "repos públicos",
        "contributions": "Contribuciones",
        "commits": "Commits",
        "pull_requests": "Pull Requests",
        "contributed_to": "Colaboraciones",
        "public_repos": "Repos públicos",
        "no_langs": "Sin datos de lenguajes aún",
    },
}

# Crisp 14x14 vector icons (stroke-based, rendered without Nerd Font PUA glyphs
# so icons never break on machines without Nerd Fonts installed).
ICONS: dict[str, str] = {
    "contributions": (
        '<path d="M1.5 7.5h2.3l1.6-4.2 2.4 7.4 1.8-4.7 1.2 1.5h1.7" '
        'fill="none" stroke="{color}" stroke-width="1.45" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "commits": (
        '<circle cx="7" cy="7" r="2.3" fill="none" stroke="{color}" stroke-width="1.45"/>'
        '<line x1="1.2" y1="7" x2="4.7" y2="7" stroke="{color}" stroke-width="1.45" stroke-linecap="round"/>'
        '<line x1="9.3" y1="7" x2="12.8" y2="7" stroke="{color}" stroke-width="1.45" stroke-linecap="round"/>'
    ),
    "pull_requests": (
        '<circle cx="3.5" cy="3.2" r="1.6" fill="none" stroke="{color}" stroke-width="1.4"/>'
        '<circle cx="3.5" cy="10.8" r="1.6" fill="none" stroke="{color}" stroke-width="1.4"/>'
        '<circle cx="10.5" cy="10.8" r="1.6" fill="none" stroke="{color}" stroke-width="1.4"/>'
        '<line x1="3.5" y1="4.8" x2="3.5" y2="9.2" stroke="{color}" stroke-width="1.4" stroke-linecap="round"/>'
        '<path d="M7.5 3.2h1.6a1.4 1.4 0 0 1 1.4 1.4v4.6" fill="none" stroke="{color}" stroke-width="1.4" stroke-linecap="round"/>'
        '<path d="M8.6 1.8L7.2 3.2l1.4 1.4" fill="none" stroke="{color}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>'
    ),
    "contributed_to": (
        '<circle cx="3.5" cy="3.2" r="1.6" fill="none" stroke="{color}" stroke-width="1.4"/>'
        '<circle cx="10.5" cy="3.2" r="1.6" fill="none" stroke="{color}" stroke-width="1.4"/>'
        '<circle cx="7" cy="10.8" r="1.6" fill="none" stroke="{color}" stroke-width="1.4"/>'
        '<path d="M3.5 4.8v1.3a1.5 1.5 0 0 0 1.5 1.5h4a1.5 1.5 0 0 0 1.5-1.5V4.8" '
        'fill="none" stroke="{color}" stroke-width="1.4" stroke-linecap="round"/>'
        '<line x1="7" y1="7.6" x2="7" y2="9.2" stroke="{color}" stroke-width="1.4" stroke-linecap="round"/>'
    ),
    "public_repos": (
        '<path d="M2 3.3A1.3 1.3 0 0 1 3.3 2h7.4A1.3 1.3 0 0 1 12 3.3v8.4a.8.8 0 0 1-.8.8H3.3A1.3 1.3 0 0 1 2 11.2V3.3z" '
        'fill="none" stroke="{color}" stroke-width="1.4" stroke-linejoin="round"/>'
        '<line x1="4.6" y1="2.2" x2="4.6" y2="12.3" stroke="{color}" stroke-width="1.35"/>'
        '<line x1="6.8" y1="5.2" x2="9.6" y2="5.2" stroke="{color}" stroke-width="1.35" stroke-linecap="round"/>'
    ),
}


def graphql_request(token: str, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "kno4-profile-stats-generator",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL HTTP {exc.code}: {detail}") from exc

    if "errors" in body and body["errors"]:
        raise RuntimeError(f"GitHub GraphQL errors: {json.dumps(body['errors'])}")
    return body["data"]


def fetch_metrics(token: str, username: str, exclude_langs: set[str]) -> dict[str, Any]:
    overview_query = """
    query($login: String!) {
      user(login: $login) {
        createdAt
        pullRequests { totalCount }
        repositoriesContributedTo(
          first: 1
          contributionTypes: [COMMIT, PULL_REQUEST, ISSUE, REPOSITORY]
        ) {
          totalCount
        }
        repositories(
          first: 100
          ownerAffiliations: OWNER
          privacy: PUBLIC
          isFork: false
          orderBy: { field: UPDATED_AT, direction: DESC }
        ) {
          totalCount
          nodes {
            stargazerCount
            languages(first: 10, orderBy: { field: SIZE, direction: DESC }) {
              edges {
                size
                node { name }
              }
            }
          }
        }
      }
    }
    """
    data = graphql_request(token, overview_query, {"login": username})
    user = data.get("user")
    if not user:
        raise RuntimeError(f"GitHub user '{username}' not found.")

    created_year = int(user["createdAt"][:4])
    current_year = dt.datetime.now(dt.timezone.utc).year

    year_fragments: list[str] = []
    for year in range(created_year, current_year + 1):
        year_fragments.append(
            f'y{year}: contributionsCollection('
            f'from: "{year}-01-01T00:00:00Z", to: "{year}-12-31T23:59:59Z"'
            f") {{ totalCommitContributions restrictedContributionsCount "
            f"contributionCalendar {{ totalContributions }} }}"
        )

    years_query = f"query($login: String!) {{ user(login: $login) {{ {' '.join(year_fragments)} }} }}"
    years_data = graphql_request(token, years_query, {"login": username})["user"]

    total_commits = 0
    total_contributions = 0
    for year in range(created_year, current_year + 1):
        bucket = years_data.get(f"y{year}") or {}
        total_commits += int(bucket.get("totalCommitContributions", 0))
        cal = bucket.get("contributionCalendar") or {}
        total_contributions += int(cal.get("totalContributions", 0))

    repos = user["repositories"]["nodes"]
    total_stars = sum(int(repo.get("stargazerCount", 0)) for repo in repos)

    lang_bytes: dict[str, int] = {}
    for repo in repos:
        edges = (repo.get("languages") or {}).get("edges") or []
        for edge in edges:
            name = edge["node"]["name"]
            if name.lower() in exclude_langs:
                continue
            lang_bytes[name] = lang_bytes.get(name, 0) + int(edge["size"])

    total_bytes = sum(lang_bytes.values())
    ranked = sorted(lang_bytes.items(), key=lambda item: item[1], reverse=True)[:5]
    languages = [
        {
            "name": name,
            "bytes": size,
            "pct": (size / total_bytes * 100.0) if total_bytes > 0 else 0.0,
        }
        for name, size in ranked
    ]

    return {
        "username": username,
        "since_year": created_year,
        "contributions": total_contributions,
        "commits": total_commits,
        "pull_requests": int(user["pullRequests"]["totalCount"]),
        "contributed_to": int(user["repositoriesContributedTo"]["totalCount"]),
        "public_repos": int(user["repositories"]["totalCount"]),
        "stars": total_stars,
        "languages": languages,
    }


def format_number(value: int) -> str:
    return f"{value:,}"


def format_pct(pct: float) -> str:
    if 0 < pct < 0.1:
        return "<0.1%"
    return f"{pct:.1f}%"


def render_stats_svg(metrics: dict[str, Any], theme_name: str, locale_name: str) -> str:
    t = THEMES[theme_name]
    loc = LOCALES[locale_name]
    accents = t["accents"]

    right_meta = f"@{metrics['username']} · {loc['since']} {metrics['since_year']}"
    if metrics.get("stars", 0) > 0:
        right_meta = f"★ {format_number(metrics['stars'])} · {right_meta}"

    rows = [
        ("contributions", loc["contributions"], format_number(metrics["contributions"]), accents[0]),
        ("commits", loc["commits"], format_number(metrics["commits"]), accents[1]),
        ("pull_requests", loc["pull_requests"], format_number(metrics["pull_requests"]), accents[2]),
        ("contributed_to", loc["contributed_to"], format_number(metrics["contributed_to"]), accents[3]),
        ("public_repos", loc["public_repos"], format_number(metrics["public_repos"]), accents[4]),
    ]

    row_markup: list[str] = []
    start_y = 61
    step_y = 26
    for idx, (icon_key, label, value, color) in enumerate(rows):
        y = start_y + idx * step_y
        icon_y = y - 11
        icon_svg = ICONS[icon_key].format(color=color)
        row_markup.append(
            f'  <g transform="translate(18, {icon_y})">{icon_svg}</g>\n'
            f'  <text x="41" y="{y}" class="label">{escape(label)}</text>\n'
            f'  <text x="402" y="{y}" text-anchor="end" class="value">{escape(value)}</text>'
        )

    title_text = escape(f"GitHub Stats — @{metrics['username']}")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{CARD_WIDTH}" height="{CARD_HEIGHT}" viewBox="0 0 {CARD_WIDTH} {CARD_HEIGHT}" role="img" aria-labelledby="title">
  <title id="title">{title_text}</title>
  <style>
    .prompt {{ font-family: {FONT_FAMILY}; font-size: 12.5px; font-weight: 700; fill: {t['prompt']}; }}
    .heading {{ font-family: {FONT_FAMILY}; font-size: 12.5px; font-weight: 600; fill: {t['title']}; }}
    .meta {{ font-family: {FONT_FAMILY}; font-size: 10.5px; font-weight: 400; fill: {t['muted']}; }}
    .label {{ font-family: {FONT_FAMILY}; font-size: 12px; font-weight: 400; fill: {t['label']}; }}
    .value {{ font-family: {FONT_FAMILY}; font-size: 12.5px; font-weight: 600; fill: {t['text']}; }}
  </style>
  <rect x="0.5" y="0.5" width="{CARD_WIDTH - 1}" height="{CARD_HEIGHT - 1}" rx="8" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>
  <text x="18" y="24" class="prompt">❯</text>
  <text x="31" y="24" class="heading">{escape(loc['stats_title'])}</text>
  <text x="402" y="24" text-anchor="end" class="meta">{escape(right_meta)}</text>
  <line x1="18" y1="36" x2="402" y2="36" stroke="{t['divider']}" stroke-width="1"/>
{chr(10).join(row_markup)}
</svg>
"""


def compute_bar_widths(langs: list[dict[str, Any]], total_width: float) -> list[float]:
    if not langs:
        return []
    total_pct = sum(item["pct"] for item in langs)
    if total_pct <= 0:
        return [total_width / len(langs)] * len(langs)

    min_seg = 4.0
    raw = [(item["pct"] / total_pct) * total_width for item in langs]
    adjusted = [max(w, min_seg) for w in raw]
    overflow = sum(adjusted) - total_width
    if overflow > 0:
        largest_idx = max(range(len(adjusted)), key=lambda i: adjusted[i])
        adjusted[largest_idx] = max(min_seg, adjusted[largest_idx] - overflow)
    return adjusted


def render_langs_svg(metrics: dict[str, Any], theme_name: str, locale_name: str) -> str:
    t = THEMES[theme_name]
    loc = LOCALES[locale_name]
    accents = t["accents"]
    langs: list[dict[str, Any]] = metrics.get("languages") or []

    bar_x = 18.0
    bar_y = 49.0
    bar_w = 384.0
    bar_h = 8.0

    segments_markup: list[str] = []
    rows_markup: list[str] = []

    if langs:
        widths = compute_bar_widths(langs, bar_w)
        cursor = bar_x
        for idx, (lang, seg_w) in enumerate(zip(langs, widths)):
            color = accents[idx % len(accents)]
            # Add a subtle 1px overlap on non-final segments to prevent anti-aliasing seams.
            draw_w = seg_w + (0.6 if idx < len(langs) - 1 else 0.0)
            segments_markup.append(
                f'    <rect x="{cursor:.2f}" y="{bar_y:.0f}" width="{draw_w:.2f}" height="{bar_h:.0f}" fill="{color}"/>'
            )
            cursor += seg_w

        start_y = 78
        step_y = 22
        for idx, lang in enumerate(langs):
            y = start_y + idx * step_y
            color = accents[idx % len(accents)]
            rows_markup.append(
                f'  <circle cx="22.5" cy="{y - 4}" r="3.5" fill="{color}"/>\n'
                f'  <text x="35" y="{y}" class="label">{escape(lang["name"])}</text>\n'
                f'  <text x="402" y="{y}" text-anchor="end" class="value">{escape(format_pct(lang["pct"]))}</text>'
            )
    else:
        rows_markup.append(
            f'  <text x="18" y="96" class="meta">{escape(loc["no_langs"])}</text>'
        )

    title_text = escape(f"Top Languages — @{metrics['username']}")
    clip_id = f"bar-clip-{theme_name}-{locale_name}"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{CARD_WIDTH}" height="{CARD_HEIGHT}" viewBox="0 0 {CARD_WIDTH} {CARD_HEIGHT}" role="img" aria-labelledby="title">
  <title id="title">{title_text}</title>
  <defs>
    <clipPath id="{clip_id}">
      <rect x="{bar_x:.0f}" y="{bar_y:.0f}" width="{bar_w:.0f}" height="{bar_h:.0f}" rx="4"/>
    </clipPath>
  </defs>
  <style>
    .prompt {{ font-family: {FONT_FAMILY}; font-size: 12.5px; font-weight: 700; fill: {t['prompt']}; }}
    .heading {{ font-family: {FONT_FAMILY}; font-size: 12.5px; font-weight: 600; fill: {t['title']}; }}
    .meta {{ font-family: {FONT_FAMILY}; font-size: 10.5px; font-weight: 400; fill: {t['muted']}; }}
    .label {{ font-family: {FONT_FAMILY}; font-size: 12px; font-weight: 400; fill: {t['label']}; }}
    .value {{ font-family: {FONT_FAMILY}; font-size: 12px; font-weight: 600; fill: {t['text']}; }}
  </style>
  <rect x="0.5" y="0.5" width="{CARD_WIDTH - 1}" height="{CARD_HEIGHT - 1}" rx="8" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>
  <text x="18" y="24" class="prompt">❯</text>
  <text x="31" y="24" class="heading">{escape(loc['langs_title'])}</text>
  <text x="402" y="24" text-anchor="end" class="meta">{escape(loc['public_repos_tag'])}</text>
  <line x1="18" y1="36" x2="402" y2="36" stroke="{t['divider']}" stroke-width="1"/>
  <rect x="{bar_x:.0f}" y="{bar_y:.0f}" width="{bar_w:.0f}" height="{bar_h:.0f}" rx="4" fill="{t['track']}"/>
  <g clip-path="url(#{clip_id})">
{chr(10).join(segments_markup)}
  </g>
{chr(10).join(rows_markup)}
</svg>
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate GitHub profile SVG stat cards.")
    parser.add_argument("--username", default=os.environ.get("GH_USERNAME", "kno4"))
    parser.add_argument("--out-dir", default=os.environ.get("OUT_DIR", "assets"))
    parser.add_argument(
        "--exclude-langs",
        default=os.environ.get("EXCLUDE_LANGS", ""),
        help="Comma-separated language names to ignore (case-insensitive).",
    )
    parser.add_argument(
        "--input-json",
        default=None,
        help="Optional pre-fetched metrics JSON file (skips GitHub API call).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    exclude_langs = {
        lang.strip().lower() for lang in args.exclude_langs.split(",") if lang.strip()
    }

    if args.input_json:
        metrics = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    else:
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            print("Error: GH_TOKEN or GITHUB_TOKEN environment variable is required.", file=sys.stderr)
            return 1
        metrics = fetch_metrics(token, args.username, exclude_langs)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for locale_name in LOCALES:
        for theme_name in THEMES:
            stats_path = out_dir / f"stats-{locale_name}-{theme_name}.svg"
            langs_path = out_dir / f"langs-{locale_name}-{theme_name}.svg"
            stats_path.write_text(
                render_stats_svg(metrics, theme_name, locale_name), encoding="utf-8"
            )
            langs_path.write_text(
                render_langs_svg(metrics, theme_name, locale_name), encoding="utf-8"
            )

    print(f"Generated 8 Tokyo Night SVG cards in {out_dir}/ for @{metrics['username']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
