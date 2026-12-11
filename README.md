# 求职投递看板 · Job Application Tracker

[![CI](https://github.com/Alien0728/job-application-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/Alien0728/job-application-tracker/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Alien0728/job-application-tracker)](https://github.com/Alien0728/job-application-tracker/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A small local job-application tracker: a Kanban board for every application, from "want to apply" to offer. It runs on your own machine, stores everything in one SQLite file, and needs nothing but Python 3 (standard library only, no `pip install`).

The interface is in Chinese and English: switch with the 中文 / EN button in the header. The first visit follows your browser's language, and the choice is remembered. A detailed Chinese guide is in [使用说明.md](使用说明.md).

![The board in English, with example applications](docs/screenshot.png)

<sub>The same board in Chinese: [docs/screenshot-zh.png](docs/screenshot-zh.png). All companies in the screenshots are made up.</sub>

## Features

- **Board and list views.** Drag a card to another column to change its status. Every status change is logged with its date.
- **Stages:** 想投 (want to apply) → 已投递 (applied) → **Review** (employer viewed your profile) → 测评/笔试 (assessment) → 面试中 (interviewing) → Offer, plus 未通过 (rejected), 招聘已关闭 (job closed: the employer took the job down; the applied date is kept) and 已放弃 (withdrawn). The three share the board's last column.
- **Auto-fill from a job link.** The job link is the first field in the form. Paste a link (or click 自动填写 / press Enter) and the board reads that job page to fill the company, role, location, salary and channel, only into fields that are still empty, plus work mode and job type if you haven't picked them. Works with LinkedIn, most company careers pages (Workday, Greenhouse, Lever…), Glassdoor, Indeed and other pages with schema.org `JobPosting` data. JobStreet asks for a human check, so it can't be read: only the channel is filled in.
- **Profile-view counter.** When JobStreet / LinkedIn tells you an employer viewed your profile, click **+1 查看** on the card. Each view is stored with its date. The first view moves an "applied" card to Review automatically.
- **Summary:** applications sent, in progress, profiles viewed (and total views), reply rate, interviews, offers.
- **接下来 (Up next):** a button in the header opens a side panel listing upcoming interviews, tests and follow-ups by date. The button shows how many there are and turns red when something is due today or overdue.
- **Stale flag:** applied / Review cards with no change for 14 days are marked so you remember to follow up.
- **Work mode:** each application is On-site (default), Hybrid or Remote. Filter by it, and Hybrid / Remote show as a tag on the card.
- **Job type:** Full-time (default) or Contract. A contract can record its length in months (1–120, optional), shown on the card as e.g. "Contract · 6 个月". Filter and sort by it.
- **Sortable list view:** click a column header to sort ascending, again for descending, a third time to go back to the default (newest created first). Empty values always sort last, and the choice is remembered.
- Search, filter by stage, city, work mode or job type, light and dark themes.
- **Chinese / English interface.** Switching language changes only what is shown: stored values (statuses, resume choice and so on) stay the same, and CSV export uses the current language. The server's error messages follow the page's language too (`X-Job-Tracker-Lang: en` header; errors also carry a `code`).
- **Export / backup:** under 数据与备份 in the header: CSV export (opens in Excel), JSON backup and import (merges by last-updated time; re-importing an unchanged backup changes nothing). A dot on the button reminds you when you haven't backed up for 14 days.

## Quick start

Download the latest zip from [Releases](https://github.com/Alien0728/job-application-tracker/releases) (or clone the repo) and unzip it anywhere.

| | |
|---|---|
| **macOS** | Double-click `启动求职看板.command` |
| **Windows** | Double-click `启动求职看板.bat` |
| **Any OS** | `python3 server.py` |

Your browser opens at <http://127.0.0.1:8765>. Keep the launcher window open while you use the board; closing it stops the server.

The first run creates `job_applications.db` next to `server.py` with one example record, which you can delete.

### Options

| | Default | |
|---|---|---|
| `--no-open` | | Start without opening the browser |
| `JOB_TRACKER_DB` | `./job_applications.db` | Path to the database file |
| `JOB_TRACKER_PORT` | `8765` | Port. If it is busy, the next 9 ports are tried |

```bash
JOB_TRACKER_DB=~/Dropbox/jobs.db JOB_TRACKER_PORT=9000 python3 server.py --no-open
```

## Your data

- All records live in a single SQLite file, `job_applications.db`. It is listed in `.gitignore` and never committed.
- **Back up** by copying that file (with the server stopped), or open 数据与备份 → 导出备份 in the board for a JSON file.
- **Move to another computer** by copying the whole folder, database included.
- The server listens on `127.0.0.1` only and accepts requests only with a local `Host` header and a custom request header, so other websites can't read or change your data. The page loads its fonts from Google Fonts. Auto-fill requests the job page you gave it, from your machine, only when you ask, and only for public web addresses. Nothing else leaves your machine.

### Querying with SQL

```sql
-- sqlite3 job_applications.db
SELECT 公司, 职位, 状态, 工作方式, 工作类型, 合同月数, 被查看次数, 下一步日期 FROM v_applications;
SELECT status, count(*) FROM applications GROUP BY status;
```

| Table / view | Contents |
|---|---|
| `applications` | One row per application |
| `status_history` | One row per status change |
| `profile_views` | One row per profile view (`viewed_on` date) |
| `v_applications` | Readable view with Chinese column names, work mode, job type, contract months and view count |

## Project layout

```
server.py               HTTP server + SQLite storage + JSON API (standard library only)
jobinfo.py              Reads a job page for auto-fill (standard library only)
static/                 The built front end that server.py serves (generated from web/, committed)
web/                    Front-end source: React 19 + TypeScript, built with Vite
使用说明.md              User guide (Chinese)
启动求职看板.command      macOS launcher
启动求职看板.bat          Windows launcher
```

### API

| Method | Path | |
|---|---|---|
| `GET` | `/api/applications` | All applications, with `history` and `views` |
| `PUT` | `/api/applications/{id}` | Create or update one application (see below) |
| `DELETE` | `/api/applications/{id}` | Delete one application |
| `POST` | `/api/import` | Import a JSON backup |
| `POST` | `/api/job-info` | `{"url": …}` → fields read from that job page (`502` with `code: blocked` / `busy` / `fetch_failed` and the `channel` if the page can't be read) |
| `GET` | `/api/info` | Database path |

Write requests must send the header `X-Job-Tracker: 1`.

`PUT` uses optimistic concurrency so two open tabs can't overwrite each other. The body must include `baseUpdatedAt`: `null` to create, or the `updatedAt` the page last saw to update. If the stored version has changed since, the server answers `409` with the current record (or `null` if it was deleted) and saves nothing. The page then merges both sides' edits, or shows the conflicting fields. A request without `baseUpdatedAt` gets `428` (an old page that needs reloading). The server sets `updatedAt` itself. A new application must start as `wish` or `applied`, and an application's applied date is never cleared once set.

When the server starts with an older database, it migrates the schema automatically (for example, adding the Review or Job closed status, or the `work_mode`, `job_type` and `contract_months` columns; existing applications become full-time). It also repairs applied dates that older versions cleared when a card moved past Review, and aligns the first "applied" history entry with the applied date.

## Development

```
tests/test_server.py    Unit + API tests (standard library only)
tests/test_e2e.py       Browser tests with Playwright; skipped if Playwright isn't installed
web/src/**/*.test.ts    Front-end unit tests (Vitest)
```

The page is written in React + TypeScript under `web/`. Running the board needs only Python, because the build output in `static/` is committed. After changing anything in `web/`, rebuild and commit `static/` together with the source (CI fails if they differ):

```bash
cd web
npm ci                  # Node 22.12+ or 24
npm run dev             # http://localhost:5173 with hot reload; /api goes to server.py on port 8765
JOB_TRACKER_API=http://127.0.0.1:8799 npm run dev   # same, against a server.py on another port (e.g. a test database)
npm test                # Vitest
npm run build           # type-check, then write ../static/
```

```bash
python3 -m unittest discover -s tests -v             # no dependencies needed
pip install -r requirements-dev.txt                  # ruff + Playwright, for lint and browser tests
python -m playwright install chromium
ruff check .
```

### CI / CD

Changes reach `main` only through pull requests:

1. Push a branch and open a pull request into `main`.
2. CI runs on it. `main` is protected: no direct pushes (admins included), every CI check must pass, history stays linear, no force pushes or deletion.
3. When CI passes on the pull request's head commit, the **Auto-merge** workflow (`.github/workflows/auto-merge.yml`) squash-merges it and deletes the branch. Mark a pull request as a draft to keep it open. Pull requests from forks and from Dependabot are never merged automatically.

- **CI** (`.github/workflows/ci.yml`) runs on every push to `main` and every pull request:
  - **Lint:** `ruff check`, and a guard that fails if a database file is ever committed.
  - **Frontend:** type-check, Vitest, and a fresh build that must match the committed `static/`.
  - **Test:** the unit and API tests on Ubuntu (Python 3.9 and 3.13), macOS and Windows.
  - **Browser test:** Playwright + Chromium drives the real page: add an application, +1 a view, sort and filter.
- **Release** (`.github/workflows/release.yml`) runs when you push a version tag. It reruns the full CI, then builds a zip with only the files needed to run the board (no tests, no database) and publishes it as a GitHub Release:

  ```bash
  git tag v1.0.0
  git push origin v1.0.0
  ```
- **Dependabot** opens monthly pull requests to update the GitHub Actions and the dev tools.

## License

[MIT](LICENSE)
