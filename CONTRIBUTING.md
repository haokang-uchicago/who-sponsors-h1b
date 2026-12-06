# Contributing: Git Workflow

We use **one personal branch per person** and a shared, always-working `main`.

| Person | Branch | Owns |
|---|---|---|
| Xinyao Huang | `xinyao` | `ingestion/`, `databricks/streaming_*` |
| Tingting Wang | `tingting` | `sql/cloudsql/`, `databricks/batch_*` |
| Junyisun Cai | `junyisun` | `snowflake/` |
| Hao Kang | `hao` | `app/`, `mcp_server/`, repo admin |

Your own docs (e.g. `snowflake/README.md`, `docs/dq_summary.md`) and the `ref/` files your stage produces count as your folder.

**Shared files** affect everyone: `docs/data_contracts.md`, `README.md`, `CONTRIBUTING.md`, `requirements.txt`, `.env.example`, `.gitignore`. Anyone can edit them, but keep those edits small and get a review (rule 5).

## The rules

1. **Only push to your own branch.** Never push directly to `main`, and never push to someone else's branch.
2. **Merge into `main` at least once a day**, before the daily stand-up, by opening a PR from your branch. Small, frequent merges beat one big merge on integration day.
3. **Sync `main` into your branch at the start of every work session**, so you are building on everyone's latest code.
4. **`main` must always run.** Unfinished or broken work stays on your branch until it works.
5. **Merging into `main`:**
   - **PR touches only your own folder** → merge it yourself once it works and the tests pass. No review needed.
   - **PR touches a shared file** → one teammate (normally Hao) reviews before merging. If Hao is unavailable, any teammate can review.
   - **PR changes a data contract** (rule 7) → the owner of every affected downstream stage approves.
6. **Never commit data or secrets.** Data lives in GCS; credentials live in your local `.env`. The `.gitignore` blocks common cases, but check `git status` before every commit.
7. **Changing a data contract?** Post in the group chat first, then update `docs/data_contracts.md` in the same PR as the code change.

## First-time setup

```bash
git clone https://github.com/haokang-uchicago/who-sponsors-h1b.git
cd who-sponsors-h1b
git checkout <your-name>            # e.g. git checkout xinyao
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                # fill in credentials
```

## Daily routine

**Start of a work session: get the latest `main`**

```bash
git checkout <your-name>
git pull origin main                # merges everyone's latest work into your branch
```

**While working: commit often**

```bash
git status                          # check nothing unexpected (data, .env) is staged
git add <files>
git commit -m "Add Greenhouse poller with retry and rate limit"
git push origin <your-name>
```

**Before stand-up: open a PR into `main`**

```bash
gh pr create --base main --head <your-name> --title "<what this adds>" --body "<what changed, how you tested it>"
```

Or on GitHub: **Pull requests → New pull request → base: `main`, compare: `<your-name>`**.

After it is merged, keep working on the same branch. Run `git pull origin main` next time you start.

## Resolving a merge conflict

Conflicts should be rare because everyone owns different folders. If `git pull origin main` reports one:

```bash
git status                          # lists conflicted files
# open each file, keep the right version between the <<<<<<< and >>>>>>> markers
git add <file>
git commit
git push origin <your-name>
```

If the conflict is in someone else's folder, ask them before choosing a version.

## Commit and PR conventions

- Everything in the repo is **in English**: code, comments, commit messages, PRs, issues.
- Commit messages: imperative and specific ("Add employer crosswalk v1", not "update").
- In the PR description, reference the issue it closes: `Closes #14`.
- To claim an issue, assign it to yourself. Self-assigning sends no notification.
- Avoid `@`-mentioning teammates unless you actually need them. Every mention sends an email.
