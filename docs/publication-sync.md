# Automatic publication updates

The **Update publications monthly** GitHub Actions workflow runs on the first day
of each month at 13:17 UTC (08:17 EST / 09:17 EDT). It can also be started from
**Actions → Update publications monthly → Run workflow**. Changes to the updater
or its configuration also run a check, so setup changes are verified immediately.

## What happens automatically

1. Read public ORCID works, arXiv author results, and Crossref records.
2. Match papers to existing entries by DOI, arXiv identifier, or exact normalized
   title. Preprint and publisher versions with matching identifiers/titles share
   one entry. Existing entries are never deleted.
3. Add new papers and update verified bibliographic metadata and DOI links.
   arXiv-only updates do not replace a manually specified conference year/venue.
4. Preserve custom presentation, local PDF, code, project, thumbnail, and homepage
   selection fields. A recognized in-preparation/under-review/in-press status is
   updated only after publisher DOI metadata confirms publication. Journal papers
   without final volume information are marked Early access. Curated author-name
   formatting is preserved, and DOI capitalization is not rewritten.
5. Use `IVE_Diagram.jpg` as the default thumbnail for newly discovered papers.
6. Commit the bibliography and follow-up queue, and explicitly dispatch the site's
   deployment workflow when the bibliography changes.
7. In a separate job, create an issue assigned to `kmgovind` for each new paper,
   asking for a paper-specific thumbnail, presentation, project/code links,
   homepage selection, and a quick metadata review.

The issues are the secondary tasks and notifications. Assignment and the mention
use GitHub's notification system. To receive emails, enable email notifications
for participation/mentions in your GitHub notification settings. No email
password, paid API key, or personal access token is required by this workflow.
Closing a task prevents it from being recreated. If the notification job fails,
the committed queue allows it to retry on the next run.

A small monthly state commit records successful checks even when no paper has
changed. This keeps an infrequently updated public repository active so GitHub's
idle-schedule policy does not stop the monthly checks. A state-only change does
not rebuild the website or create a new-paper notification.

## Configuration

Edit `.github/publication-sync.json` for author identity, corroborating coauthors
and affiliations, notification assignee, default thumbnail, and ignored IDs.

- ORCID: `0009-0000-1827-1480`
- Bibliography: `_bibliography/papers.bib`
- Persistent follow-ups: `.github/publication-followups.json`
- Monthly check state: `.github/publication-sync-state.json`

The existing bibliography is the initial baseline: old papers do not receive
new-paper tasks merely because slides or thumbnails are missing.

Identity is important: name-only matches are not automatically published. Outside
ORCID, an exact author-name match also needs a known coauthor or affiliation.
If a future paper has entirely new collaborators and no indexed affiliation,
add the coauthor/affiliation to the configuration or add the paper to ORCID.
Private manuscripts and work absent from the public sources cannot be discovered.
Searches are capped at 100 results per query; the report warns if this is exceeded.
Substantially renamed preprints may need a manual merge if the publisher does not
link the arXiv record to its DOI. Add IDs to `ignore_dois` or `ignore_arxiv` to keep
an unwanted discovery out of the site.

API failures are retried and reported as workflow warnings. An all-source outage
fails the run before changing the bibliography. Check the run log and uploaded
`publication-sync-report` artifact for coverage/warnings. GitHub's ordinary
workflow-failure notifications apply; publication checks are not real-time.

## Manual enrichment

After a new-paper task arrives, edit its entry in `papers.bib`:

```bibtex
  preview = {paper-specific-preview.png},
  ppt = {My_Presentation.pptx},
  website = {/projects/my-project/},
  code = {https://github.com/kmgovind/my-repository},
  selected = {true}
```

Images belong in `assets/img/publication_preview/`; PPTX files in `assets/pptx/`.
A PDF presentation can use `slides = {presentation.pdf}` in `assets/pdf/`, or a
public URL. The updater does not guess which presentation belongs to a paper.
The default IVE thumbnail still generates an explicit thumbnail-review checkbox.

## Local checks

Python 3.10 or later is sufficient; the scripts use only the standard library.

```bash
python3 -m unittest discover -s tests -p 'test_publication*.py' -v
python3 _scripts/sync_publications.py --dry-run --report /tmp/publication-sync-report.json
```

A dry run writes only the requested report. To apply metadata locally, omit
`--dry-run`. The notification script requires `GH_TOKEN` and `GITHUB_REPOSITORY`;
the hosted workflow supplies these with the built-in repository token.

## GitHub requirements

The workflow must be on the repository's default branch to run on schedule.
Issues and GitHub Actions must be enabled. It requests only the permissions
needed by each job: bibliography writes and workflow dispatch in the updater;
issue creation in the follow-up job. Branch protection that prohibits bot pushes
must be adjusted or the workflow changed to create pull requests.

GitHub does not trigger a normal push deployment for a push made using
`GITHUB_TOKEN`. The explicit `workflow_dispatch` of `deploy.yml` handles this.

References:

- [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)
- [ORCID public-data API](https://info.orcid.org/documentation/api-tutorials/api-tutorial-read-data-on-a-record/)
- [arXiv API](https://info.arxiv.org/help/api/user-manual.html)
- [GitHub workflow triggers](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow)
