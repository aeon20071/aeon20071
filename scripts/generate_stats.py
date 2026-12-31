#!/usr/bin/env python3
"""Generate the GitHub profile stats section with zero third-party dependencies.

Runtime: Python 3.9+ (standard library only).
Inputs : PROFILE_TOKEN (optional, needs repo scope), GITHUB_TOKEN (fallback),
         GITHUB_USERNAME
Outputs: refreshes the README.md block between the START/END_SECTION:stats markers.

Private repo count is only visible to a token with repo scope; when the running
token cannot read it, fall back to FALLBACK_PRIVATE_REPOS so the line stays put.
"""

import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

LOGIN = os.environ.get("GITHUB_USERNAME", "aeon20071")
TOKEN = os.environ.get("PROFILE_TOKEN", "") or os.environ.get("GITHUB_TOKEN", "")
API_ROOT = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README = os.path.join(ROOT, "README.md")

BAR_WIDTH = 18
FALLBACK_PRIVATE_REPOS = 3
START_MARKER = "<!--START_SECTION:stats-->"
END_MARKER = "<!--END_SECTION:stats-->"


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
    data = {
        "login": LOGIN,
        "repos": 0,
        "private_repos": 0,
        "stars": 0,
        "forks": 0,
        "followers": 0,
        "total_contributions": None,
        "current_streak": None,
        "longest_streak": None,
        "languages": {},
        "source": "rest",
    }

    repos = []
    try:
        # Authenticated endpoint: exposes owned_private_repos when the token
        # has repo scope. Falls back to the public profile otherwise.
        try:
            me = api_get("/user")
            data["private_repos"] = me.get("owned_private_repos", 0)
            data["repos"] = me.get("public_repos", 0)
            data["followers"] = me.get("followers", 0)
        except Exception:
            user = api_get("/users/" + LOGIN)
            data["repos"] = user.get("public_repos", 0)
            data["followers"] = user.get("followers", 0)

        for page in range(1, 6):
            chunk = api_get(
                "/users/%s/repos?per_page=100&page=%d&type=owner&sort=updated"
                % (LOGIN, page)
            )
            repos.extend(chunk)
            if len(chunk) < 100:
                break

        data["stars"] = sum(r.get("stargazers_count", 0) for r in repos)
        data["forks"] = sum(r.get("forks_count", 0) for r in repos)
        for repo in repos:
            lang = repo.get("language")
            if lang:
                data["languages"][lang] = data["languages"].get(lang, 0) + 1
    except Exception as exc:  # noqa: BLE001 - keep previous README alive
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
            days = [d for w in cal["weeks"] for d in w["contributionDays"]]
            days.sort(key=lambda d: d["date"])
            counts = [d["contributionCount"] for d in days]
            data["total_contributions"] = cal["totalContributions"]
            if counts:
                trimmed = list(counts)
                if trimmed[-1] == 0:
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


def bar(n, maximum):
    if maximum <= 0:
        return "░" * BAR_WIDTH
    filled = round(n / maximum * BAR_WIDTH)
    return "█" * filled + "░" * (BAR_WIDTH - filled)


def render_stats(data):
    total = "—" if data["total_contributions"] is None else format(data["total_contributions"], ",")
    longest = "—" if data["longest_streak"] is None else str(data["longest_streak"])
    private = data["private_repos"] or FALLBACK_PRIVATE_REPOS

    head = [
        "> 📜 %d Public · %d Private Repositories" % (data["repos"], private),
        "> ⭐ %d Stars · 🍴 %d Forks" % (data["stars"], data["forks"]),
        "> 🏆 %s Contributions this year · 🔥 Longest streak %s days" % (total, longest),
    ]

    langs = sorted(data["languages"].items(), key=lambda kv: (-kv[1], kv[0]))
    body = ["💬 Mostly Code In"]
    if langs:
        maximum = langs[0][1]
        for name, count in langs:
            body.append("%-11s %2d repos  %s" % (name, count, bar(count, maximum)))

    return "\n".join(head) + "\n\n```\n" + "\n".join(body) + "\n```"


def update_readme(section):
    with open(README, encoding="utf-8") as handle:
        markdown = handle.read()

    pattern = re.compile(
        r"(" + re.escape(START_MARKER) + r")[\s\S]*?(" + re.escape(END_MARKER) + r")"
    )
    if not pattern.search(markdown):
        print("WARN: stats markers not found in README", file=sys.stderr)
        return

    markdown = pattern.sub(
        lambda m: m.group(1) + "\n\n" + section + "\n\n" + m.group(2),
        markdown,
    )
    with open(README, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(markdown)
    print("Updated README stats section")


def main():
    data = collect_data()
    update_readme(render_stats(data))
    print("Data source: " + data["source"])


if __name__ == "__main__":
    main()
