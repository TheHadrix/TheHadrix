"""Update the dynamic Featured Projects section in README.md.

Uses only the Python standard library so CI needs no extra packages.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

START_MARKER = "<!-- PINNED:START -->"
END_MARKER = "<!-- PINNED:END -->"
MAX_PINNED = 4
README_PATH = Path("README.md")


def _parse_next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        section = [item.strip() for item in part.split(";")]
        if len(section) >= 2 and section[1] == 'rel="next"':
            url = section[0]
            if url.startswith("<") and url.endswith(">"):
                return url[1:-1]
    return None


def fetch_repos(username: str, token: str | None = None) -> list[dict]:
    """Fetch all public repositories owned by username using pagination."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": f"{username}-Profile-Updater",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    encoded_user = urllib.parse.quote(username, safe="")
    url: str | None = (
        f"https://api.github.com/users/{encoded_user}/repos"
        "?type=owner&per_page=100&sort=updated"
    )
    repos: list[dict] = []

    while url:
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                page_data = json.loads(resp.read().decode("utf-8"))
                if not isinstance(page_data, list):
                    raise RuntimeError(f"Unexpected GitHub API payload: {type(page_data)}")
                repos.extend(page_data)
                url = _parse_next_link(resp.headers.get("Link"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"GitHub API HTTP {exc.code}: {body}") from exc

    return repos


def select_featured_repos(
    repos: list[dict], username: str, limit: int = MAX_PINNED
) -> list[dict]:
    """Exclude forks/archived/private/profile repos and rank by stars, forks, recency."""
    user_lower = username.lower()
    eligible = [
        repo
        for repo in repos
        if not repo.get("fork")
        and not repo.get("archived")
        and not repo.get("private")
        and str(repo.get("name", "")).lower() != user_lower
    ]
    eligible.sort(
        key=lambda r: (
            int(r.get("stargazers_count", 0)),
            int(r.get("forks_count", 0)),
            str(r.get("pushed_at", "")),
        ),
        reverse=True,
    )
    return eligible[:limit]


def build_card_html(username: str, repo: dict) -> str:
    name = str(repo["name"])
    html_url = html.escape(str(repo["html_url"]), quote=True)
    alt = html.escape(name, quote=True)
    q_user = urllib.parse.quote(username, safe="")
    q_repo = urllib.parse.quote(name, safe="")

    base = f"https://github-readme-stats.vercel.app/api/pin/?username={q_user}&repo={q_repo}"
    dark_src = (
        f"{base}&bg_color=161b22&title_color=00d4ff&icon_color=00d4ff"
        "&text_color=c9d1d9&border_color=30363d&border_radius=10"
    )
    light_src = (
        f"{base}&bg_color=f6f8fa&title_color=0077b6&icon_color=0077b6"
        "&text_color=24292f&border_color=d0d7de&border_radius=10"
    )

    return (
        f'<a href="{html_url}">'
        "<picture>"
        f'<source media="(prefers-color-scheme: dark)" srcset="{html.escape(dark_src, quote=True)}" />'
        f'<source media="(prefers-color-scheme: light)" srcset="{html.escape(light_src, quote=True)}" />'
        f'<img width="48%" alt="{alt}" src="{html.escape(dark_src, quote=True)}" />'
        "</picture>"
        "</a>"
    )


def render_pinned_block(username: str, repos: list[dict]) -> str:
    cards = [build_card_html(username, repo) for repo in repos]
    rows: list[str] = []
    for i in range(0, len(cards), 2):
        pair = "\n  &nbsp;\n  ".join(cards[i : i + 2])
        rows.append(f"  {pair}")
    body = "\n  <br />\n".join(rows)
    return f'{START_MARKER}\n<p align="center">\n{body}\n</p>\n{END_MARKER}'


def update_readme(readme_path: Path, block: str) -> None:
    content = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"{re.escape(START_MARKER)}[\s\S]*?{re.escape(END_MARKER)}"
    )
    if not pattern.search(content):
        raise RuntimeError(
            f"Missing {START_MARKER} / {END_MARKER} markers in {readme_path}"
        )
    updated = pattern.sub(lambda _: block, content, count=1)
    readme_path.write_text(updated, encoding="utf-8", newline="\n")


def main() -> int:
    username = (
        os.environ.get("GITHUB_USERNAME")
        or os.environ.get("GITHUB_REPOSITORY_OWNER")
        or "TheHadrix"
    )
    token = os.environ.get("GITHUB_TOKEN") or None

    try:
        repos = fetch_repos(username, token=token)
        selected = select_featured_repos(repos, username, limit=MAX_PINNED)
        if not selected:
            raise RuntimeError("No eligible public repositories found to feature.")
        block = render_pinned_block(username, selected)
        update_readme(README_PATH, block)
    except Exception as exc:
        print(f"Error updating featured projects: {exc}", file=sys.stderr)
        return 1

    names = ", ".join(
        f"{r['name']} ({r.get('stargazers_count', 0)}*)" for r in selected
    )
    print(f"Updated {len(selected)} featured projects: {names}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
