#!/usr/bin/env python3
"""Create one assigned GitHub follow-up per newly discovered publication."""
import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class GitHub:
    def __init__(self, repository, token):
        self.base = "https://api.github.com/repos/" + repository
        self.token = token

    def request(self, path, body=None):
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Authorization": "Bearer " + self.token,
                                                  "Accept": "application/vnd.github+json",
                                                  "X-GitHub-Api-Version": "2022-11-28",
                                                  "Content-Type": "application/json",
                                                  "User-Agent": "PublicationFollowup/1.0"})
        # Never blindly retry a POST: a timeout could have created the issue.
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)

    def issues(self):
        issues, page = [], 1
        while True:
            batch = self.request(f"/issues?state=all&per_page=100&page={page}")
            issues.extend(batch)
            if len(batch) < 100:
                return issues
            page += 1


def marker(task):
    return "<!-- publication-followup:" + task["task_id"] + " -->"


def issue_body(task, config, repository):
    key = task["key"]
    paper = "https://doi.org/" + task["doi"] if task.get("doi") else "https://arxiv.org/abs/" + task["arxiv"]
    return f'''{marker(task)}
@{config['assignee']} A new paper was added automatically to your website bibliography.

**{task['title']}**

- [Paper / DOI]({paper})
- [Publication entry](https://kmgovind.github.io/publications/#{key})
- [Edit bibliography](https://github.com/{repository}/edit/HEAD/_bibliography/papers.bib)
- BibTeX key: `{key}`

The entry uses **`{config['default_preview']}` as its default thumbnail**. Please review these personal details:

- [ ] Replace the default IVE diagram with a paper-specific thumbnail (`preview`), or confirm that the IVE diagram is appropriate.
- [ ] Add the associated presentation, if available (`ppt` for `assets/pptx/`, or `slides` for `assets/pdf/` or a public URL).
- [ ] Add a related project page (`website`), if applicable.
- [ ] Add code, video, or supplementary links, if available (`code`, `video`, `supp`).
- [ ] Decide whether to feature the paper on the homepage (`selected`).
- [ ] Check the title, author order, venue, publication status, and paper links.

Some items may not apply. Close this task when the entry is complete; the monthly check will not recreate a closed task.
'''


def notify(client, tasks, config, repository):
    if not tasks:
        return []
    existing = client.issues()
    created = []
    for task in tasks:
        if any(marker(task) in (issue.get("body") or "") for issue in existing):
            continue
        payload = {"title": "Add publication details: " + task["title"],
                   "body": issue_body(task, config, repository), "assignees": [config["assignee"]]}
        issue = client.request("/issues", payload)
        existing.append(issue)
        created.append(issue["html_url"])
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    config = json.loads((args.root / ".github/publication-sync.json").read_text())
    tasks = json.loads((args.root / config["followups"]).read_text())
    repository = os.environ["GITHUB_REPOSITORY"]
    client = GitHub(repository, os.environ["GH_TOKEN"])
    for url in notify(client, tasks, config, repository):
        print("Created follow-up task:", url)


if __name__ == "__main__":
    main()
