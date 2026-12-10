#!/usr/bin/env python3
"""Generate GitHub profile stat cards with zero third-party dependencies.

Runtime: Python 3.9+ (standard library only).
Inputs : GITHUB_TOKEN (optional but recommended), GITHUB_USERNAME
Outputs: assets/github-stats.svg, assets/streak-stats.svg
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

LOGIN = os.environ.get("GITHUB_USERNAME", "aeon20071")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
API_ROOT = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

FONT = "Segoe UI, Helvetica, Arial, sans-serif"
C_BG_TOP = "#0d1117"
C_BG_BOTTOM = "#161b22"
C_BORDER = "#30363d"
C_PRIMARY = "#e8eaed"
C_MUTED = "#8b949e"
C_BLUE = "#4285f4"
C_BLUE_LIGHT = "#58a6ff"


# --------------------------------------------------------------------------- #
# API helpers
# --------------------------------------------------------------------------- #

def api_get(path):
    req = urllib.request.Request(
        API_ROOT + path,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "profile-stats-generator",
            "X-GitHub-Api-Version": "2022-11-28",
            **({"Authorization": "Bearer " + TOKEN} if TOKEN else {}),
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def api_graphql(query, variables):
    if not TOKEN:
        return None
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        API_ROOT + "/graphql",
        data=payload,
        headers={
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "profile-stats-generator",
            "Authorization": "Bearer " + TOKEN,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def collect_data():
    """Collect all numbers used by the cards. Network errors are non-fatal."""
    data = {
        "login": LOGIN,
        "repos": 0,
        "stars": 0,
        "forks": 0,
        "followers": 0,
        "total_contributions": None,
        "current_streak": None,
        "longest_streak": None,
        "source": "rest",
    }

    try:
        user = api_get("/users/" + LOGIN)
        data["repos"] = user.get("public_repos", 0)
        data["followers"] = user.get("followers", 0)

        repos = []
        for page in range(1, 6):
            chunk = api_get("/users/%s/repos?per_page=100&page=%d&type=owner&sort=updated" % (LOGIN, page))
            repos.extend(chunk)
            if len(chunk) < 100:
                break
        data["stars"] = sum(r.get("stargazers_count", 0) for r in repos)
        data["forks"] = sum(r.get("forks_count", 0) for r in repos)
    except Exception as exc:  # noqa: BLE001 - keep previous card alive
        print("WARN: REST data unavailable: %s" % exc, file=sys.stderr)

    query = """
    query($login:String!, $from:DateTime!, $to:DateTime!) {
      user(login:$login) {
        contributionsCollection(from:$from, to:$to) {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }
    """
    now = datetime.now(timezone.utc)
    try:
        result = api_graphql(
            query,
            {
                "login": LOGIN,
                "from": (now - timedelta(days=365)).isoformat(),
                "to": now.isoformat(),
            },
        )
        if result and not result.get("errors"):
            cal = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]
            data["total_contributions"] = cal["totalContributions"]
            days = [d for w in cal["weeks"] for d in w["contributionDays"]]
            days.sort(key=lambda d: d["date"])
            counts = [d["contributionCount"] for d in days]
            if counts:
                trimmed = list(counts)
                if trimmed[-1] == 0:  # today not contributed yet -> start from yesterday
                    trimmed.pop()
                current = 0
                for value in reversed(trimmed):
                    if value > 0:
                        current += 1
                    else:
                        break
                longest = run = 0
                for value in counts:
                    if value > 0:
                        run += 1
                        longest = max(longest, run)
                    else:
                        run = 0
                data["current_streak"] = current
                data["longest_streak"] = longest
            data["source"] = "graphql"
    except Exception as exc:  # noqa: BLE001
        print("WARN: contribution data unavailable: %s" % exc, file=sys.stderr)

    return data


# --------------------------------------------------------------------------- #
# SVG helpers
# --------------------------------------------------------------------------- #

def esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def defs():
    return """
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="%s"/>
      <stop offset="1" stop-color="%s"/>
    </linearGradient>
    <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="%s"/>
      <stop offset="1" stop-color="%s"/>
    </linearGradient>
  </defs>""" % (C_BG_TOP, C_BG_BOTTOM, C_BLUE, C_BLUE_LIGHT)


def header(title, subtitle):
    return """
  <rect x="16" y="20" width="30" height="3" rx="1.5" fill="url(#accent)"/>
  <text x="16" y="48" fill="%s" font-family="%s" font-size="16" font-weight="700" letter-spacing="0.6">%s</text>
  <text x="504" y="47" text-anchor="end" fill="%s" font-family="%s" font-size="11">%s</text>""" % (
        C_PRIMARY, FONT, esc(title), C_MUTED, FONT, esc(subtitle)
    )


def cell(x, y, label, value, highlight=False):
    color = C_BLUE_LIGHT if highlight else C_PRIMARY
    return """
  <rect x="%d" y="%d" width="222" height="52" rx="8" fill="#ffffff" fill-opacity="0.025" stroke="%s" stroke-opacity="0.7"/>
  <text x="%d" y="%d" fill="%s" font-family="%s" font-size="11" letter-spacing="0.4">%s</text>
  <text x="%d" y="%d" fill="%s" font-family="%s" font-size="20" font-weight="700">%s</text>""" % (
        x, y, C_BORDER,
        x + 14, y + 20, C_MUTED, FONT, esc(label),
        x + 14, y + 42, color, FONT, esc(value),
    )


def stats_svg(data):
    total = "—" if data["total_contributions"] is None else format(data["total_contributions"], ",")
    longest = "—" if data["longest_streak"] is None else str(data["longest_streak"])
    body = (
        cell(16, 66, "PUBLIC REPOS", format(data["repos"], ","), True)
        + cell(250, 66, "TOTAL STARS", format(data["stars"], ","), True)
        + cell(16, 128, "TOTAL FORKS", format(data["forks"], ","))
        + cell(250, 128, "FOLLOWERS", format(data["followers"], ","))
        + cell(16, 190, "CONTRIBUTIONS / YEAR", total)
        + cell(250, 190, "LONGEST STREAK", longest + (" days" if longest != "—" else ""))
    )
    return """<svg xmlns="http://www.w3.org/2000/svg" width="520" height="262" viewBox="0 0 520 262" role="img" aria-label="GitHub statistics for %s">%s
  <rect x="1" y="1" width="518" height="260" rx="14" fill="url(#bg)" stroke="%s"/>%s%s
</svg>
""" % (esc(LOGIN), defs(), C_BORDER, header("GITHUB STATS", "@" + LOGIN), body)


def streak_svg(data):
    current = "—" if data["current_streak"] is None else str(data["current_streak"])
    longest = "—" if data["longest_streak"] is None else str(data["longest_streak"])
    total = "—" if data["total_contributions"] is None else format(data["total_contributions"], ",")
    return """<svg xmlns="http://www.w3.org/2000/svg" width="520" height="164" viewBox="0 0 520 164" role="img" aria-label="Contribution streak for %s">%s
  <rect x="1" y="1" width="518" height="162" rx="14" fill="url(#bg)" stroke="%s"/>%s
  <rect x="16" y="66" width="212" height="78" rx="10" fill="#ffffff" fill-opacity="0.03" stroke="%s"/>
  <text x="32" y="91" fill="%s" font-family="%s" font-size="11" letter-spacing="0.5">CURRENT STREAK</text>
  <text x="32" y="127" fill="%s" font-family="%s" font-size="28" font-weight="700">%s <tspan font-size="13" font-weight="400" fill="%s">days</tspan></text>
  <rect x="240" y="66" width="126" height="78" rx="10" fill="#ffffff" fill-opacity="0.025" stroke="%s"/>
  <text x="254" y="91" fill="%s" font-family="%s" font-size="11">LONGEST</text>
  <text x="254" y="127" fill="%s" font-family="%s" font-size="22" font-weight="700">%s</text>
  <rect x="378" y="66" width="126" height="78" rx="10" fill="#ffffff" fill-opacity="0.025" stroke="%s"/>
  <text x="392" y="91" fill="%s" font-family="%s" font-size="11">THIS YEAR</text>
  <text x="392" y="127" fill="%s" font-family="%s" font-size="22" font-weight="700">%s</text>
</svg>
""" % (
        esc(LOGIN), defs(), C_BORDER, header("CONTRIBUTION STREAK", "last 365 days"),
        C_BORDER, C_MUTED, FONT, C_BLUE_LIGHT, FONT, current, C_MUTED,
        C_BORDER, C_MUTED, FONT, C_PRIMARY, FONT, longest,
        C_BORDER, C_MUTED, FONT, C_PRIMARY, FONT, total,
    )


def write(name, content):
    path = os.path.join(ASSETS, name)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    print("Wrote " + path)


def main():
    os.makedirs(ASSETS, exist_ok=True)
    data = collect_data()
    write("github-stats.svg", stats_svg(data))
    write("streak-stats.svg", streak_svg(data))
    print("Data source: " + data["source"])


if __name__ == "__main__":
    main()
