"""GitHub: your projects' issues, pull requests and releases, through GitHub's API with a fine-grained token you make
for just the repositories you choose (github.com, Settings, Developer settings, Fine-grained tokens). The token is
kept protected like your AI keys and never shown again.

Reading asks first (it goes online). Opening an issue or adding a comment asks every time (it is public). Atlas never
merges, deletes or changes settings on GitHub.
"""

from __future__ import annotations

import re
from typing import Any, Callable

import httpx

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

API = "https://api.github.com"
REPO = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")


class GitHub:
    def __init__(self, token: Callable[[], str], client: httpx.AsyncClient | None = None):
        self.token, self.client = token, client

    async def call(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> Any:
        tok = self.token()
        if not tok:
            raise ToolError("No GitHub token yet. Make a fine-grained token for the repositories you choose (github.com, "
                            "Settings, Developer settings) and add it in Atlas's Settings, GitHub.")
        headers = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Atlas"}
        client = self.client or httpx.AsyncClient(timeout=20)
        try:
            r = await client.request(method, API + path, json=body, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise ToolError("Could not reach GitHub. Check the internet connection.") from exc
        finally:
            if self.client is None:
                await client.aclose()
        if r.status_code == 401:
            raise ToolError("GitHub did not accept the token. Make a new one and add it in Settings.")
        if r.status_code in (403, 404):
            raise ToolError("GitHub says this token cannot see that (it may not include that repository, or lack that "
                            "permission).")
        if r.status_code >= 400:
            raise ToolError(f"GitHub answered with an error ({r.status_code}).")
        return r.json() if r.content else {}


def _repo(a: dict) -> str:
    repo = str(a.get("repo") or "").strip().removeprefix("https://github.com/").strip("/")
    if not REPO.fullmatch(repo):
        raise ToolError("Which repository? Give it as owner/name, for example my-name/my-project.")
    return repo


def build_github_tools(gh: GitHub) -> dict[str, Tool]:
    async def repos(a):
        items = await gh.call("GET", "/user/repos", params={"per_page": 50, "sort": "updated"})
        return ToolResult(True, "\n".join(f"- {r['full_name']}" + (" (private)" if r.get("private") else "")
                                          + (f": {r['description']}" if r.get("description") else "") for r in items)
                          or "This token sees no repositories.")

    async def issues(a):
        repo = _repo(a)
        state = a.get("state") if a.get("state") in ("open", "closed", "all") else "open"
        items = [i for i in await gh.call("GET", f"/repos/{repo}/issues", params={"state": state, "per_page": 30})
                 if "pull_request" not in i]
        body = "\n".join(f"- #{i['number']} {i['title']} ({i['state']}, by {i['user']['login']}, "
                         f"{i.get('comments', 0)} comments)" for i in items) or f"No {state} issues."
        return ToolResult(True, wrap_untrusted(f"issues in {repo}", body).render())

    async def issue(a):
        repo, n = _repo(a), int(a.get("number") or 0)
        i = await gh.call("GET", f"/repos/{repo}/issues/{n}")
        comments = await gh.call("GET", f"/repos/{repo}/issues/{n}/comments", params={"per_page": 20})
        text = f"#{n} {i['title']} ({i['state']})\n{i.get('body') or ''}\n\n" + "\n".join(
            f"{c['user']['login']}: {c['body'][:600]}" for c in comments)
        return ToolResult(True, wrap_untrusted(f"issue #{n} in {repo}", text[:12000]).render())

    async def pulls(a):
        repo = _repo(a)
        items = await gh.call("GET", f"/repos/{repo}/pulls", params={"state": "open", "per_page": 30})
        return ToolResult(True, wrap_untrusted(f"pull requests in {repo}", "\n".join(
            f"- #{p['number']} {p['title']} ({p['head']['ref']} → {p['base']['ref']}, by {p['user']['login']}"
            + (", draft" if p.get("draft") else "") + ")" for p in items) or "No open pull requests.").render())

    async def releases(a):
        repo = _repo(a)
        items = await gh.call("GET", f"/repos/{repo}/releases", params={"per_page": 10})
        return ToolResult(True, "\n".join(f"- {r['tag_name']}: {r.get('name') or ''} ({str(r.get('published_at') or 'draft')[:10]})"
                                          for r in items) or "No releases yet.")

    async def create(a):
        repo = _repo(a)
        title = str(a.get("title") or "").strip()
        if not title:
            raise ToolError("What should the issue be called?")
        i = await gh.call("POST", f"/repos/{repo}/issues", {"title": title[:250], "body": str(a.get("body") or "")[:20000]})
        return ToolResult(True, f"Opened issue #{i['number']} in {repo}: {i['html_url']}")

    async def comment(a):
        repo, n = _repo(a), int(a.get("number") or 0)
        text = str(a.get("body") or "").strip()
        if not text:
            raise ToolError("What should the comment say?")
        c = await gh.call("POST", f"/repos/{repo}/issues/{n}/comments", {"body": text[:20000]})
        return ToolResult(True, f"Commented on #{n} in {repo}: {c['html_url']}")

    s, n = {"type": "string"}, {"type": "integer"}
    return {
        "github_repos": Tool("github_repos", "The GitHub repositories the user's token can see.", _obj({}, []),
                             lambda a: Risk.EXTERNAL, repos),
        "github_issues": Tool("github_issues", "List a repository's issues (open, closed or all).",
                              _obj({"repo": s, "state": s}, ["repo"]), lambda a: Risk.EXTERNAL, issues),
        "github_issue_read": Tool("github_issue_read", "Read one issue or pull request with its comments.",
                                  _obj({"repo": s, "number": n}, ["repo", "number"]), lambda a: Risk.EXTERNAL, issue),
        "github_pulls": Tool("github_pulls", "List a repository's open pull requests.", _obj({"repo": s}, ["repo"]),
                             lambda a: Risk.EXTERNAL, pulls),
        "github_releases": Tool("github_releases", "List a repository's releases.", _obj({"repo": s}, ["repo"]),
                                lambda a: Risk.EXTERNAL, releases),
        "github_issue_create": Tool("github_issue_create", "Open an issue in a repository (public; asks every time).",
                                    _obj({"repo": s, "title": s, "body": s}, ["repo", "title"]), lambda a: Risk.EXTERNAL,
                                    create),
        "github_comment": Tool("github_comment", "Comment on an issue or pull request (public; asks every time).",
                               _obj({"repo": s, "number": n, "body": s}, ["repo", "number", "body"]),
                               lambda a: Risk.EXTERNAL, comment),
    }
