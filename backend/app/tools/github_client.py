import httpx
from pydantic import BaseModel


class GitHubRepoInfo(BaseModel):
    full_name: str
    description: str | None = None
    default_branch: str
    stargazers_count: int
    html_url: str


class GitHubClient:
    """Lightweight GitHub REST API client."""

    def __init__(self, token: str | None = None) -> None:
        self.token = token
        self.base_url = "https://api.github.com"

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/vnd.github+json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def get_repo(self, owner: str, repo: str) -> GitHubRepoInfo:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{self.base_url}/repos/{owner}/{repo}", headers=self._headers())
            resp.raise_for_status()
            d = resp.json()
            return GitHubRepoInfo(
                full_name=d["full_name"],
                description=d.get("description"),
                default_branch=d["default_branch"],
                stargazers_count=d["stargazers_count"],
                html_url=d["html_url"],
            )

    async def list_issues(self, owner: str, repo: str, limit: int = 10) -> list[dict]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{self.base_url}/repos/{owner}/{repo}/issues",
                headers=self._headers(),
                params={"per_page": limit},
            )
            resp.raise_for_status()
            return [
                {"number": i["number"], "title": i["title"], "state": i["state"], "url": i["html_url"]}
                for i in resp.json()
            ]
