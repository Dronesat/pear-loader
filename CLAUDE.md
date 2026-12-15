# pear-loader

Interactive CLI that loads a CSV dataset (EGI accounting, ~1.3M rows) into
PostgreSQL and MongoDB, and can delete the table or show database size. Also
includes a synthetic data generator to make bigger CSVs for load testing, and a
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

Run everything from the repo root (`pear-loader/`) as modules:

```bash
python3 -m pear_loader                      # main menu
python3 -m synthetic.generate               # make a bigger CSV
python3 -m synthetic.preview                # chart page for a generated CSV
python3 -m pear_loader.opensearch_db [rows] # load into OpenSearch (optional row limit)
```

Paths in `Dataset` and `opensearch_db.py` are relative (`data/...`), so run from
the repo root. Python 3, standard library only. Requires `psql`, `mongosh`,
`mongoimport` on PATH.

## Layout

```
pear-loader/
├── pear_loader/        the loader package
├── synthetic/          synthetic data generator and preview
├── data/               CSV files and preview pages (git-ignored)
└── logs/               per-database load timings (git-ignored)
```

## Architecture

- `pear_loader/__main__.py`: `Menu`: main menu picks a database, sub-menu runs
  `load` / `delete` / `size`. Databases are registered in the list at the
  bottom. All databases are constructed before the menu shows (so MongoDB asks
  for its password at start-up).
- `pear_loader/dataset.py`: frozen `Dataset` dataclass: `csv_file`
  (`data/egi-accounting.csv`), `table`, `database`, `user` (defaults to the
  Linux username). `columns()` reads the CSV header, `file_size_mb()`.
- `pear_loader/database.py`: abstract `Database` base class (`load`, `delete`,
  `size`) plus shared helpers:
  - `ensure(label, exists, create)` for "create if missing" steps.
  - `choose_csv()` lists `data/*.csv` (smallest first, skipping `.partial.csv`)
    and swaps the choice into a copy of the frozen `Dataset` via `replace()`.
  - `timer(label)` context manager: prints the elapsed time and appends one line
    (file, size, time, or the failure) to the log.
  - `log` property: logger writing to `logs/<name>.log` (e.g. `postgresql.log`,
    `mongodb.log`), set up once per database.
- `pear_loader/postgres_db.py`: `PostgresDB`.
- `pear_loader/mongo_db.py`: `MongoDB`.
- `pear_loader/opensearch_db.py`: standalone script, **not** a `Database`
  subclass and not in the menu (see OpenSearch notes).
- `synthetic/generate.py`, `synthetic/preview.py`: see Synthetic data.

To add a database: subclass `Database` and set `name` (it also names the log
file), implement the three methods, and add it to the list passed to
`Menu(...)`. In `load()`, start with `self.choose_csv()` and wrap the copy step
in `with self.timer("CSV copy"):`.

## PostgreSQL notes

- Role and database creation run as the superuser via `sudo -u postgres psql`
  (`_run_as_postgres`). Table work runs as the Linux user with
  `psql -d <database>` (`_query`, peer auth).
- `_run_as_postgres` connects to the default `postgres` database, so don't use it
  for table operations; use `_query` instead.
- Every column is `TEXT`. Table and column names are double-quoted, so they are
  case-sensitive; always quote `"{ds.table}"` in SQL.
- Data is loaded with psql's client-side `\copy`.

## MongoDB notes

- The constructor prompts for the user's password; it is passed to `mongosh` and
  `mongoimport` as `-u/-p` (`self.auth`), so it is currently visible in the
  process list.
- Each action prompts for admin credentials, which are passed through env vars
  (`MONGO_ADMIN_USER`, `MONGO_ADMIN_PWD`) so they never appear in the process
  list. A new user's password goes through `MONGO_PWD`.
- `_run` executes JavaScript with `mongosh --eval` and returns the **last line**
  of output; return a single line (e.g. `JSON.stringify(...)`) when you need data.
- Every field is imported as a string via `mongoimport --columnsHaveTypes`; the
  header row is skipped in Python and the file is sent on stdin.
- A database only exists once it has a collection, so `delete` drops the
  collection and the empty database goes with it.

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

## Conventions

- `subprocess.run` with an argument list (no `shell=True`), `check=True`.
- Secrets go through env vars or `getpass`, never on the command line.
- Short one-line docstrings and brief comments explaining *why*.
- User-facing status via plain `print` ("Creating ...", "... already exists", "Done").
- Defaults: table `egi_table`, database `egi-accounting`, CSV
  `data/egi-accounting.csv`.
- Time the load step with `Database.timer` so results land in `logs/`.