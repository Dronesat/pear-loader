# pear-loader

Interactive CLI that loads a CSV dataset (EGI accounting, ~1.3M rows) into
PostgreSQL and MongoDB, and can delete the table, show database size, time bulk
updates and run a set of representative queries. Also includes a synthetic data
generator to make bigger CSVs for load testing (reachable from the menu), and a
standalone OpenSearch loader.

## How I want you to work

- **Do not edit, create or delete files.** Show the suggested code in your reply
  and I will implement it myself.
- Point to where it goes as `file.py:line` and say what it replaces.
- Explain *why* briefly, especially for anything non-obvious (quoting, auth, etc.).
- Match the existing style (see Conventions). Keep suggestions small and focused.
- Running read-only commands to inspect things is fine. Don't run commands that
  change databases (load/drop/create) or write to `data/` (e.g. the generator)
  unless I ask.
- Don't `cat` or fully read any CSV in `data/`; the real one is ~1.3M lines and
  generated ones are several times bigger. Use `head`.

## Running

Dependencies are managed with `uv` (`pyproject.toml`, `uv.lock`). Run
everything from the repo root (`pear-loader/`) as modules:

```bash
uv run -m pear_loader                      # main menu (also runs generate/preview)
uv run -m synthetic.generate               # make a bigger CSV
uv run -m synthetic.preview                # chart page for a generated CSV
uv run -m pear_loader.opensearch_db [rows] # load into OpenSearch (optional row limit)
```

Paths in `Dataset` and `opensearch_db.py` are relative (`data/...`), so run from
the repo root (`logs/` and `queries/` are found relative to the code). Python
>= 3.12 (`.python-version` pins 3.14; nested same-quote f-strings in
`postgres_db.py` need 3.12+). The only third-party package is `pymongo`; add
others with `uv add <name>`. Requires `psql` and `mongoimport` on PATH
(`mongosh` only for running `queries/queries.js` by hand).

## Layout

```
pear-loader/
├── pear_loader/        the loader package
├── synthetic/          synthetic data generator and preview
├── queries/            representative queries: queries.sql (run by the menu),
│                       queries.js (mongosh copy, run by hand)
├── data/               CSV files and preview pages (git-ignored)
└── logs/               per-database load timings (git-ignored)
```

## Architecture

- `pear_loader/__main__.py`: `Menu(databases, tools)`: the main menu numbers the
  databases first, then the tools (`(label, function)` pairs: "Generate
  synthetic data" → `generate.main`, "View synthetic data" → `preview.main`).
  A database's sub-menu runs `load` / `delete` / `size` / `update` / `queries`.
  Both lists are at the bottom. `_run_tool` catches `SystemExit` so a tool can
  bail out back to the menu; `_db_menu` does not, so a `SystemExit` there (e.g.
  failed MongoDB login, no CSVs) quits the program.
- `pear_loader/dataset.py`: frozen `Dataset` dataclass: `csv_file`
  (`data/egi-accounting.csv`), `table`, `database`, `user` (defaults to the
  Linux username). `columns()` reads the CSV header, `file_size_mb()`.
- `pear_loader/database.py`: abstract `Database` base class (`load`, `delete`,
  `size`, `update`, `queries`) plus shared helpers:
  - `QUESTIONS`: the six representative queries in plain English, each with the
    query pattern it exercises; `show_questions()` prints them and waits for
    Enter. Keep it in step with `queries/queries.sql`, `queries/queries.js` and
    `QUERIES` in `mongo_db.py` (same numbering and titles).
  - `ensure(label, exists, create)` for "create if missing" steps.
  - `choose_csv()` lists `data/*.csv` (smallest first, skipping `.partial.csv`)
    and swaps the choice into a copy of the frozen `Dataset` via `replace()`.
  - `timer(label)` context manager: prints the elapsed time and appends one line
    (file, size, time, or the failure) to the log.
  - `log` property: logger writing to `logs/<name>.log` (e.g. `postgresql.log`,
    `mongodb.log`), set up once per database. `LOG_DIR` is next to the code, not
    the working directory.
- `pear_loader/postgres_db.py`: `PostgresDB`.
- `pear_loader/mongo_db.py`: `MongoDB`.
- `pear_loader/opensearch_db.py`: standalone script, **not** a `Database`
  subclass and not in the menu (see OpenSearch notes).
- `synthetic/generate.py`, `synthetic/preview.py`: see Synthetic data.

To add a database: subclass `Database` and set `name` (it also names the log
file), implement the five methods, and add it to the list passed to
`Menu(...)`. In `load()`, start with `self.choose_csv()`, wrap the copy step
in `with self.timer("CSV copy"):`, then create the unique index (see below).
`update()` asks "Updates per record [1]" and times all rounds with
`self.timer(f"update x{rounds}")`; `queries()` runs the six queries inside
`self.timer("queries")`.

Shared behaviour across databases (keep them matching so timings compare):

- Unique index on `time, site, vo, ce, benchmark, infra, federation`, created
  after the copy. Loading the same rows again is refused as duplicates.
- `update` sets `job_count` to `-r` (as a string) on every row in round `r`: a
  new value each round so the database really writes, and negative so it can't
  clash with real data. Afterwards `job_count` no longer holds real values.
- `time` is text holding 19-digit nanoseconds, so string comparison works for
  time ranges in queries.

## PostgreSQL notes

- Role and database creation run as the superuser via `sudo -u postgres psql`
  (`_run_as_postgres`). Table work runs as the Linux user with
  `psql -d <database>` (`_query`, peer auth).
- `_run_as_postgres` connects to the default `postgres` database, so don't use it
  for table operations; use `_query` instead.
- Every column is `TEXT`. Table and column names are double-quoted, so they are
  case-sensitive; always quote `"{ds.table}"` in SQL.
- Data is loaded with psql's client-side `\copy`; empty cells become `NULL`.
- The unique index is `"<table>_key"` with `NULLS NOT DISTINCT` (PostgreSQL 15+)
  so rows that differ only by empty cells still count as duplicates.
- `update` parses the row count from psql's `UPDATE <n>` status line.
- `queries` runs `queries/queries.sql` with `psql -f`, passing the table as
  `-v table=...` (used as `:"table"`, which psql quotes) and `ON_ERROR_STOP=1`
  (without it psql keeps going after a failed query and exits 0, so
  `check=True` never notices). `\timing on` in the file prints each query's
  time. It calls `show_questions()` first.

## MongoDB notes

- Uses `pymongo` for everything except the CSV load. Nothing is asked at
  start-up: the first action calls `_admin_login()`, which prompts for admin
  username/password, connects with `authSource="admin"` (default host,
  localhost) and pings, since pymongo connects lazily. The client and
  `self.db` are kept for the rest of the session; a failed login raises
  `SystemExit`.
- `load` creates the user (role `root`) if missing, asking for its password via
  `getpass`; otherwise it asks for the existing user's password. That password
  is kept in `self.password` and passed to `mongoimport` as `-u/-p`, so it is
  currently visible in the process list (breaks the "secrets never on the
  command line" convention).
- The CSV goes in with `mongoimport` (much faster than inserting from Python).
  Every field is imported as a string via `--columnsHaveTypes`; the header row
  is skipped in Python and the file is sent on stdin, opened unbuffered so
  mongoimport starts right after the header.
- A database only exists once it has a collection, so `delete` drops the
  collection and the empty database goes with it.
- `QUERIES` in `mongo_db.py` holds the six aggregation pipelines, built from
  shared pieces (`DATE`: nanoseconds → date, `CPU`, `JOBS`, `ROUND`). `JOBS`
  counts empty `job_count` (cloud rows) as 0, matching Postgres where `SUM`
  skips `NULL`. `queries` times each pipeline (around `list(...)`, not the
  printing). Unlike Postgres it does not call `show_questions()`.
- `queries/queries.js` is a mongosh copy of the same pipelines for running by
  hand; it hard-codes `db.egi_table`.

## OpenSearch notes

- `opensearch_db.py` ignores `Dataset`: `URL` (`https://localhost:9200`),
  `INDEX` (`egi_table`) and `CSV_FILE` are constants at the top.
- Credentials come from `~/.opensearch.netrc` (host `localhost`) and the CA from
  `~/.opensearch-ca.pem`; both are read at import time. Requests use `urllib`
  with Basic auth.
- The index has a strict, typed mapping (`TYPES`: `time` as date, counts as
  long, hours as double, everything else keyword). `time` is converted from
  nanoseconds to milliseconds, and empty cells are left out.
- Rows go in via `_bulk` in batches of `BATCH_SIZE` (10,000). `_bulk` returns
  200 even when rows fail, so `load` checks `errors` on every reply.

## Synthetic data

See `synthetic/README.md` for the details.

- `generate.py`: `Generator` keeps the last 12 real months as templates and
  writes whole future months, each scaled by a seeded random amount within
  ±`VARIATION` (20%) and split into daily or hourly rows whose parts sum exactly
  (`split`, using integer millionths of hours). The output is
  `data/egi-accounting-x<N>-<daily|hourly>.csv`, written as `.partial.csv` first
  and renamed when finished. It prints totals to check each database against.
- Deterministic: `SEED = 42`, one `random.Random` per month, using only
  `rng.random()`. Keep it that way so the same input always gives the same file.
- Timestamps are nanoseconds; choices past `MAX_YEAR` (2261) are refused.
- `preview.py`: reads a generated CSV once, keeping running totals, and writes
  a `.html` chart page next to it.
- Both expose `main()`, which the menu calls as a tool. Raise `SystemExit` with
  a message to bail out: the menu prints it and returns instead of quitting.

## Conventions

- `subprocess.run` with an argument list (no `shell=True`), `check=True`.
- Secrets go through env vars or `getpass`, never on the command line.
- Short one-line docstrings and brief comments explaining *why*.
- User-facing status via plain `print` ("Creating ...", "... already exists", "Done").
- Defaults: table `egi_table`, database `egi-accounting`, CSV
  `data/egi-accounting.csv`.
- Time the load, update and query steps with `Database.timer` so results land
  in `logs/`.
- Use the `Database` base class's helpers (`ensure`, `choose_csv`, `timer`,
  `show_questions`) rather than re-implementing them per database.