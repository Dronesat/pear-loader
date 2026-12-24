import subprocess
from pathlib import Path

from pear_loader.database import Database

QUERIES_SQL = Path(__file__).resolve().parent.parent / "queries" / "queries.sql"

class PostgresDB(Database):
    name = "PostgreSQL"

    def _run_as_postgres(self, sql):
        """Run one SQL command as the postgres superuser and return its output"""
        result = subprocess.run(
            ["sudo", "-u", "postgres", "psql", "-tAc", sql],  # -tAc: print just value
            capture_output=True, text=True, check=True,
        )
        return result.stdout.strip()
    
    def _exists(self, sql):
        return self._run_as_postgres(sql) == "1"
    
    def _query(self, sql):
        """Run one SQL command on the dataset's database and return its output"""
        result = subprocess.run(
            ["psql", "-d", self.ds.database, "-tAc", sql],  # -tAc: print just value
            capture_output=True, text=True, check=True,
        )
        return result.stdout.strip()

    def _table_exists(self):
        return self._query(f"SELECT 1 FROM pg_tables WHERE tablename = '{self.ds.table}'") == "1"

    def load(self):
        self.choose_csv()
        ds = self.ds
        self.ensure(f"user {ds.user}",
                    self._exists(f"SELECT 1 FROM pg_roles WHERE rolname = '{ds.user}'"),
                    lambda: self._run_as_postgres(f'CREATE ROLE "{ds.user}" WITH LOGIN SUPERUSER'))

        self.ensure(f"database {ds.database}",
                    self._exists(f"SELECT 1 FROM pg_database WHERE datname = '{ds.database}'"),
                    lambda: self._run_as_postgres(f'CREATE DATABASE "{ds.database}" OWNER "{ds.user}"'))

        # One TEXT column per CSV header, then load the file with psql's \copy
        column_defs = ", ".join(f'"{c}" TEXT' for c in ds.columns())
        create_sql = f'CREATE TABLE IF NOT EXISTS "{ds.table}" ({column_defs})'
        copy_cmd = f"\\copy \"{ds.table}\" FROM '{ds.csv_file}' WITH (FORMAT csv, HEADER true)"

        subprocess.run(["psql", "-d", ds.database, "-c", create_sql], check=True)

        with self.timer("CSV copy"):
            subprocess.run(["psql", "-d", ds.database, "-c", copy_cmd], check=True)

        # Unique index: one entry per row; NULL NOT DISTINCT so empty cells still count as duplicates
        key = ", ".join(f'"{c}"' for c in ["time", "site", "vo", "ce", "benchmark", "infra", "federation"])
        print("Creating unique index")
        self._query(f'CREATE UNIQUE INDEX IF NOT EXISTS "{ds.table}_key" '
                    f'ON "{ds.table}" ({key}) NULLS NOT DISTINCT')

        print("Done")
    
    def delete(self):
        ds = self.ds
        if not self._table_exists():
            print(f"Table {ds.table} does not exist")
            return
        self._query(f'DROP TABLE "{ds.table}"')
        print(f"Table {ds.table} deleted")

    def size(self):
        ds = self.ds
        print(f"Database {ds.database}: "
              f"{self._query(f"SELECT pg_size_pretty(pg_database_size('{ds.database}'))")}")
        
        if not self._table_exists():
            print(f"Table {ds.table} does not exist")
            return
        
        print(f"Table {ds.table}: "
              f"{self._query(f"SELECT pg_size_pretty(pg_total_relation_size('\"{ds.table}\"'))")}")

    def update(self):
        """Update every row N times (default 1) and time it"""
        ds = self.ds
        if not self._table_exists():
            print(f"Table {ds.table} does not exist")
            return
        answer = input("Updates per record [1]: ").strip() or "1"
        while not (answer.isdigit() and int(answer) > 0):
            answer = input("Please enter a whole number above 0: ").strip() or "1"
        rounds = int(answer)

        with self.timer(f"update x{rounds}"):
            for r in range(1, rounds + 1):
                # Same changes as MongoDB: a new value each round; job_count is never negative in the data
                result = self._query(f'UPDATE "{ds.table}" SET "job_count" = \'{-r}\'')
                print(f"Round {r}: {int(result.split()[-1]):,} records update")
        print("Done")

    def queries(self):
        """Run queries/queries.sql; psql's \\timing prints each query's time"""
        ds = self.ds
        if not self._table_exists():
            print(f"Table {ds.table} does not exist")
            return
        # ON_ERROR_STOP: without it psql -f carries on after a failed query and still exits 0,
        # so check=True would never notice
        self.show_questions()
        with self.timer("queries"):
            subprocess.run(["psql", "-d", ds.database, "-v", "ON_ERROR_STOP=1",
                            "-v", f"table={ds.table}", "-f", str(QUERIES_SQL)], check=True)
        print("Done")