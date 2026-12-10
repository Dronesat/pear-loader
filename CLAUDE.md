# pear-loader

Interactive CLI that loads a CSV dataset (EGI accounting, ~1.3M rows) into
PostgreSQL and MongoDB, and can delete the table or show database size.

## How I want you to work

- **Do not edit, create or delete files.** Show the suggested code in your reply
  and I will implement it myself.
- Point to where it goes as `file.py:line` and say what it replaces.
- Explain *why* briefly, especially for anything non-obvious (quoting, auth, etc.).
- Match the existing style (see Conventions). Keep suggestions small and focused.
- Running read-only commands to inspect things is fine. Don't run commands that
  change databases (load/drop/create) unless I ask.
- Don't `cat` or fully read `egi-accounting.csv`; it's ~1.3M lines. Use `head`.

## Running

```bash
cd pear-loader
python3 load_egi_accounting.py
```

Run from `pear-loader/`: the CSV path in `Dataset` is relative.
Python 3, standard library only. Requires `psql`, `mongosh`, `mongoimport` on PATH.

## Architecture

- `load_egi_accounting.py`: `Menu`: main menu picks a database, sub-menu runs
  `load` / `delete` / `size`. Databases are registered in the list at the bottom.
- `dataset.py`: frozen `Dataset` dataclass: `csv_file`, `table`, `database`,
  `user` (defaults to the Linux username). `columns()` reads the CSV header.
- `database.py`: abstract `Database` base class (`load`, `delete`, `size`) plus
  `ensure(label, exists, create)` helper for "create if missing" steps.
- `postgres_db.py`: `PostgresDB`.
- `mongo_db.py`: `MongoDB`.
- `load_egi_accounting_old.py`: old version, kept for reference only.

To add a database: subclass `Database`, implement the three methods, add it to
the list passed to `Menu(...)`.

## PostgreSQL notes

- Role and database creation run as the superuser via `sudo -u postgres psql`
  (`_run_as_postgres`). Table work runs as the Linux user with
  `psql -d <database>` (peer auth).
- `_run_as_postgres` connects to the default `postgres` database, so don't use it
  for table operations; connect to `ds.database` instead.
- Every column is `TEXT`. Table and column names are double-quoted, so they are
  case-sensitive; always quote `"{ds.table}"` in SQL.
- Data is loaded with psql's client-side `\copy`.

## MongoDB notes

- The constructor prompts for the user's password; each action prompts for admin
  credentials, which are passed through env vars (`MONGO_ADMIN_USER`,
  `MONGO_ADMIN_PWD`) so they never appear in the process list.
- `_run` executes JavaScript with `mongosh --eval` and returns the **last line**
  of output; return a single line (e.g. `JSON.stringify(...)`) when you need data.
- Every field is imported as a string via `mongoimport --columnsHaveTypes`.
- A database only exists once it has a collection.

## Conventions

- `subprocess.run` with an argument list (no `shell=True`), `check=True`.
- Secrets go through env vars or `getpass`, never on the command line.
- Short one-line docstrings and brief comments explaining *why*.
- User-facing status via plain `print` ("Creating ...", "... already exists", "Done").
- Defaults: table `egi_table`, database `egi-accounting`.