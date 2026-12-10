import subprocess

from database import Database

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

    def load(self):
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

        subprocess.run(["psql", "-d", ds.database, "-c", create_sql, "-c", copy_cmd], check=True)
        print("Done")
    
    def delete(self):
        ds = self.ds
        result = subprocess.run(
            ["psql", "-d", ds.database, "-tAc",
             f"SELECT 1 FROM pg_tables WHERE tablename = '{ds.table}'"],
             capture_output=True, text=True, check=True,
        )
        if result.stdout.strip() != "1":
            print(f"Table {ds.table} does not exist")
            return
        subprocess.run(
            ["psql", "-d", ds.database, "-c",
             f'DROP TABLE IF EXISTS "{ds.table}"'], check=True)
        print(f"Table {ds.table} deleted")

    def size(self):
        ds = self.ds
        db_sql = f"SELECT pg_size_pretty(pg_database_size('{ds.database}'))"
        table_sql = f"SELECT pg_size_pretty(pg_total_relation_size('\"{ds.table}\"'))"
        db_size = subprocess.run(
            ["psql", "-d", ds.database, "-tAc", db_sql],
            capture_output=True, text=True, check=True
            ).stdout.strip()
        table_size = subprocess.run(
            ["psql", "-d", ds.database, "-tAc", table_sql],
            capture_output=True, text=True, check=True
            ).stdout.strip()
        print(f"Database {ds.database}: {db_size}")
        print(f"Table {ds.table}: {table_size}")