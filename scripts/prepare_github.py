"""Create and configure this repository with the current Git credential.

This is an explicit publication helper. It never prints or saves the credential.
"""
from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request

OWNER = "gnsehfvlr"
NAME = "bitcoin-network-observatory"
DESCRIPTION = (
    "An open-source Bitcoin network intelligence platform for monitoring hashrate, "
    "mining pool distribution, node diversity, network health, and decentralization risks."
)
TOPICS = [
    "bitcoin", "bitcoin-core", "blockchain", "bitcoin-network", "hashrate",
    "bitcoin-mining", "mining-pools", "bitcoin-nodes", "decentralization",
    "network-monitoring", "network-analysis", "blockchain-analytics",
    "data-visualization", "open-source",
]


def credential() -> str:
    result = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        text=True, capture_output=True, check=True, timeout=20,
    )
    fields = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    token = fields.get("password")
    if not token:
        raise RuntimeError("No GitHub credential is available to create the repository")
    return token


def api(method: str, path: str, token: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        "https://api.github.com" + path, data=data, method=method,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "bitcoin-network-observatory-publication",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def main() -> None:
    token = credential()
    account = api("GET", "/user", token)
    if account.get("login", "").lower() != OWNER.lower():
        raise RuntimeError("Git credential belongs to a different GitHub account")
    try:
        repository = api("GET", f"/repos/{OWNER}/{NAME}", token)
        if repository.get("size", 0) > 0:
            raise RuntimeError("The repository already contains content; review it before publishing")
        print("Existing empty repository found")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise RuntimeError(f"GitHub repository lookup failed: HTTP {error.code}") from error
        api("POST", "/user/repos", token, {
            "name": NAME, "description": DESCRIPTION, "private": False,
            "auto_init": False, "has_issues": True,
        })
        print("Public repository created")
    api("PATCH", f"/repos/{OWNER}/{NAME}", token, {"description": DESCRIPTION})
    api("PUT", f"/repos/{OWNER}/{NAME}/topics", token, {"names": TOPICS})
    print(f"Repository configured: https://github.com/{OWNER}/{NAME}")


if __name__ == "__main__":
    main()
