import getpass
import json
import os
import subprocess

from pear_loader.database import Database

class MongoDB(Database):
    name = "MongoDB"

    # Log in as the admin first. Credentials come from environment variables,
    # so they never appear in the process list.
    LOGIN_JS = "db.getSiblingDB('admin').auth(process.env.MONGO_ADMIN_USER, process.env.MONGO_ADMIN_PWD); "
    LIST_DBS_JS = "db.adminCommand({listDatabases: 1, nameOnly: true}).databases.map(d => d.name)"

    def __init__(self, dataset):
        super().__init__(dataset)
        password = getpass.getpass("MongoDB password: ")
        self.auth = ["-u", dataset.user, "-p", password, "--authenticationDatabase", "admin"]

        # Names quoted as JavaScript strings
        self.user_js, self.db_js, self.table_js = (
            json.dumps(v) for v in (dataset.user, dataset.database, dataset.table)
        )
        self.create_collection_js = (
            f"if (!db.getCollectionNames().includes({self.table_js})) "
            f"db.createCollection({self.table_js})"
        )
    
    # ---------------------------------------------------------------------------- helpers
    def _run(self, js, db="admin", env=None):
        """Run one JavaScript command with mongosh and return the last line of its output"""
        result = subprocess.run(
            ["mongosh", db, *self.auth, "--quiet", "--eval", self.LOGIN_JS + js],
            capture_output=True, text=True,
            env={**os.environ, **(env or {})},
        )
        if result.returncode != 0:
            raise SystemExit(f"mongosh failed:\n{result.stderr.strip() or result.stdout.strip()}")
        lines = result.stdout.strip().splitlines()
        return lines[-1] if lines else ""
    
    def _admin_login(self):
        """Ask for the admin credentials used by _run"""
        os.environ["MONGO_ADMIN_USER"] = input("MongoDB admin username: ").strip()
        os.environ["MONGO_ADMIN_PWD"] = getpass.getpass("MongoDB admin password: ")
    
    def _database_exists(self):
        return self._run(f"{self.LIST_DBS_JS}.includes({self.db_js}) ? 1 : 0") == "1"
    
    def _user_exists(self):
        return self._run(f"db.getUser({self.user_js}) ? 1 : 0") == "1"
    
    def _create_user(self):
        """Create the user with the root role (MongoDB's superuser)"""
        password = getpass.getpass(f"Set a MongoDB password for {self.ds.user}: ")
        self._run(
            f"db.createUser({{user: {self.user_js}, pwd: process.env.MONGO_PWD, roles: ['root']}})",
            env={"MONGO_PWD": password},  # keeps the password off the command line
        )
    
    # ------------------------------------------------------------------------- actions
    def load(self):
        self.choose_csv()
        ds = self.ds
        self._admin_login()
        self.ensure(f"user {ds.user}", self._user_exists(), self._create_user)

        # MongoDB only creates a database once it holds a collection,
        # so creating the collection also creates the database
        self.ensure(f"database {ds.database}", self._database_exists(), lambda: None)
        self._run(self.create_collection_js, db=ds.database)

        # Every field as a string; field names come from --fields, so skip the header row
        fields = ",".join(f"{c}.string()" for c in ds.columns())
        import_cmd = [
            "mongoimport", *self.auth,
            "--db", ds.database, "--collection", ds.table,
            "--type", "csv", "--columnsHaveTypes", "--fields", fields,
        ]
        with open(ds.csv_file, newline="") as f:
            next(f)
            with self.timer("CSV copy"):
                subprocess.run(import_cmd, stdin=f, check=True)
        print("Done")
    
    def delete(self):
        self._admin_login()
        if self._database_exists():
            print(f"Deleting database {self.ds.database}")
            self._run(f"db.getCollection({self.table_js}).drop()", db=self.ds.database)
        else:
            print(f"Database {self.ds.database} not found")
        
    def size(self):
        self._admin_login()
        if not self._database_exists():
            print(f"Database {self.ds.database} does not exist")
            return

        # One line of JSON, so _run's "last line" return value holds all the stats
        stats = json.loads(self._run("JSON.stringify(db.stats())", db=self.ds.database))

        mb = 1024 * 1024
        print(f"Database:       {stats.get('db', 0)}")
        print(f"Collections:    {stats.get('collections', 0)}")
        print(f"Documents:      {stats.get('objects', 0)}")
        print(f"Data size:      {stats.get('dataSize', 0) / mb:.2f} MB")
        print(f"Storage size:   {stats.get('storageSize', 0) / mb:.2f} MB")
        print(f"Index size:     {stats.get('indexSize', 0) / mb:.2f} MB")