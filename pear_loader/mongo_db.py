import getpass
import subprocess

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from pear_loader.database import Database

MB = 1024 * 1024

class MongoDB(Database):
    name = "MongoDB"

    def __init__(self, dataset):
        super().__init__(dataset)
        # password = getpass.getpass("MongoDB password: ")
        # mongoimports loads CSV much faster than inserting rows from Python
        #self.auth = ["-u", dataset.user, "-p", password, "--authenticationDatabase", "admin"]
        self.client = None # admin connection
        self.password = None # this user's password, for mongoimport
    
    # ---------------------------------------------------------------------------- helpers
    def _admin_login(self):
        """Ask for the admin credentials and connect as the admin"""
        if self.client:
            return
        client = MongoClient(
            username=input("MongoDB admin username: ").strip(),
            password=getpass.getpass("MongoDB admin password: "), 
            authSource="admin",
        )
        try:
            client.admin.command("ping") # pymongo connects lazily so check the login now
        except PyMongoError as e:
            raise SystemExit(f"MongoDB login failed:\n{e}")
        self.client = client # only kept once the login works
        self.db = self.client[self.ds.database]
    
    def _database_exists(self):
        return self.ds.database in self.client.list_database_names()
    
    def _user_exists(self):
        return bool(self.client.admin.command("usersInfo", self.ds.user)["users"])
    
    def _create_user(self):
        """Create the user with the root role (MongoDB's superuser)"""
        self.password = getpass.getpass(f"Set a MongoDB password for {self.ds.user}: ")
        self.client.admin.command("createUser", self.ds.user, pwd=self.password, roles=["root"])
    
    # ------------------------------------------------------------------------- actions
    def load(self):
        self.choose_csv()
        ds = self.ds
        self._admin_login()
        self.ensure(f"user {ds.user}", self._user_exists(), self._create_user)

        # MongoDB only creates a database once it holds a collection,
        # so creating the collection also creates the database
        self.ensure(f"database {ds.database}", self._database_exists(), lambda: None)
        if ds.table not in self.db.list_collection_names():
            self.db.create_collection(ds.table)

        if self.password is None:
            self.password = getpass.getpass(f"MongoDB password for {ds.user}: ")
        # mongoimport loads CS much faster than inserting rows from Python
        auth = ["-u", ds.user, "-p", self.password, "--authenticationDatabase", "admin"]

        # Every field as a string; field names come from --fields, so skip the header row
        fields = ",".join(f"{c}.string()" for c in ds.columns())
        import_cmd = [
            "mongoimport", *auth,
            "--db", ds.database, "--collection", ds.table,
            "--type", "csv", "--columnsHaveTypes", "--fields", fields,
        ]
        with open(ds.csv_file, newline="") as f:
            next(f)
            with self.timer("CSV copy"):
                subprocess.run(import_cmd, stdin=f, check=True)

        # Unique index: One entry per row; a repeated 7-value combination is refused
        key = ["time", "site", "vo", "ce", "benchmark", "infra", "federation"]
        print("Creating unique index")
        self.db[ds.table].create_index([(c, 1) for c in key], unique=True)
        print("Done")
    
    def delete(self):
        self._admin_login()
        if  self._database_exists():
            print(f"Deleting database {self.ds.database}")
            self.db.drop_collection(self.ds.table)
        else:
            print(f"Database {self.ds.database} not found")
        
    def size(self):
        self._admin_login()
        if not self._database_exists():
            print(f"Database {self.ds.database} does not exist")
            return

        stats = self.db.command("dbStats")
        print(f"Database:       {stats.get('db', 0)}")
        print(f"Collections:    {stats.get('collections', 0)}")
        print(f"Documents:      {stats.get('objects', 0)}")
        print(f"Data size:      {stats.get('dataSize', 0) / MB:.2f} MB")
        print(f"Storage size:   {stats.get('storageSize', 0) / MB:.2f} MB")
        print(f"Index size:     {stats.get('indexSize', 0) / MB:.2f} MB")

    def update(self):
        """Update every record N times (default 1) and time it"""
        self._admin_login()
        answer = input("Updates per record [1]: ").strip() or "1"
        while not (answer.isdigit() and int(answer) > 0):
            answer = input("Please enter a whole number above 0: ").strip() or "1"
        rounds = int(answer)

        coll = self.db[self.ds.table]
        with self.timer(f"update x{rounds}"):
            for r in range(1, rounds + 1):
                # New value each round so MongoDB really writes; job_count is never negative in the data
                result = coll.update_many({}, {"$set": {"job_count": str(-r)}})
                print(f"Round: {r}: {result.modified_count:,} records updated")
        print("Done")