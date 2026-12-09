# 求职投递看板 · Job Application Tracker

A small local job-application tracker: a Kanban board for every application, from "want to apply" to offer. It runs on your own machine, stores everything in one SQLite file, and needs nothing but Python 3 (standard library only, no `pip install`).

The interface is in Chinese. A detailed Chinese guide is in [使用说明.md](使用说明.md).

## Features

- **Board and list views.** Drag a card to another column to change its status. Every status change is logged with its date.
- **Stages:** 想投 (want to apply) → 已投递 (applied) → **Review** (employer viewed your profile) → 测评/笔试 (assessment) → 面试中 (interviewing) → Offer, plus 未通过 (rejected) and 已放弃 (withdrawn).
- **Profile-view counter.** When JobStreet / LinkedIn tells you an employer viewed your profile, click **+1 查看** on the card. Each view is stored with its date. The first view moves an "applied" card to Review automatically.
- **Summary:** applications sent, in progress, profiles viewed (and total views), reply rate, interviews, offers.
- **接下来 (Up next):** upcoming interviews, tests and follow-ups, sorted by date, with overdue items highlighted.
- **Stale flag:** applied / Review cards with no change for 14 days are marked so you remember to follow up.
- **Work mode:** each application is On-site (default), Hybrid or Remote. Filter by it, and Hybrid / Remote show as a tag on the card.
- **Sortable list view:** click a column header to sort ascending, again for descending, a third time to go back to most-recently-updated first. Empty values always sort last, and the choice is remembered.
- Search, filter by stage, city or work mode, light and dark themes.
- **Export / backup:** CSV export (opens in Excel), JSON backup and import (merges by last-updated time).

## Quick start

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
- **Back up** by copying that file (with the server stopped), or click 导出备份 in the board for a JSON file.
- **Move to another computer** by copying the whole folder, database included.
- The server listens on `127.0.0.1` only and accepts requests only with a local `Host` header and a custom request header, so other websites can't read or change your data. The page loads its fonts from Google Fonts; nothing else leaves your machine.

### Querying with SQL

```sql
-- sqlite3 job_applications.db
SELECT 公司, 职位, 状态, 工作方式, 被查看次数, 下一步日期 FROM v_applications;
SELECT status, count(*) FROM applications GROUP BY status;
```

| Table / view | Contents |
|---|---|
| `applications` | One row per application |
| `status_history` | One row per status change |
| `profile_views` | One row per profile view (`viewed_on` date) |
| `v_applications` | Readable view with Chinese column names, work mode and view count |

## Project layout

```
server.py               HTTP server + SQLite storage + JSON API (standard library only)
index.html              The whole front end: one file, plain JavaScript, no build step
使用说明.md              User guide (Chinese)
启动求职看板.command      macOS launcher
启动求职看板.bat          Windows launcher
```

### API

| Method | Path | |
|---|---|---|
| `GET` | `/api/applications` | All applications, with `history` and `views` |
| `PUT` | `/api/applications/{id}` | Create or replace one application |
| `DELETE` | `/api/applications/{id}` | Delete one application |
| `POST` | `/api/import` | Import a JSON backup |
| `GET` | `/api/info` | Database path |

Write requests must send the header `X-Job-Tracker: 1`.

When the server starts with an older database, it migrates the schema automatically (for example, adding the Review status or the `work_mode` column).
