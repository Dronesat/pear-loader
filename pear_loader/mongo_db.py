import time
import getpass
import subprocess

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from pear_loader.database import Database

MB = 1024 * 1024

# ------------ Representative queries -------------------
DATE = {"$toDate": {"$divide": [{"$toLong": "$time"}, 1_000_000]}}  # nanoseconds -> date
CPU = {"$toDouble": "$raw_cpu_time"}
# Cloud rows have "" for job_count; count them as 0 (Postgres has NULL there, which SUM skips)
JOBS = {"$convert": {"input": "$job_count", "to": "long", "onError": 0, "onNull": 0}}
ROUND = {"$round": ["$cpu_hours", 0]}

QUERIES = [
    ("1. ATLAS CPU hours per month, 2023", [
        {"$match": {"vo": "ATLAS", "time": {"$gte": "1672531200000000000", "$lt": "1704067200000000000"}}},
        {"$group": {"_id": {"$dateToString": {"format": "%Y-%m", "date": DATE}}, "cpu_hours": {"$sum": CPU}}},
        {"$sort": {"_id": 1}},
        {"$project": {"cpu_hours": ROUND}},
    ]),
    ("2. Top 10 VOs by CPU hours", [
        {"$group": {"_id": "$vo", "cpu_hours": {"$sum": CPU}}},
        {"$sort": {"cpu_hours": -1}},
        {"$limit": 10},
        {"$project": {"cpu_hours": ROUND}},
    ]),
    ("3. Jobs per country, 2025", [
        {"$match": {"time": {"$gte": "1735689600000000000", "$lt": "1767225600000000000"}}},
        {"$group": {"_id": "$country", "jobs": {"$sum": JOBS}}},
        {"$sort": {"jobs": -1}},
    ]),
    ("4. Records for site MWT2, VO ATLAS, month 2023-09", [
        {"$match": {"time": "1693526400000000000", "site": "MWT2", "vo": "ATLAS"}},
        {"$project": {"_id": 0, "time": 1, "site": 1, "vo": 1, "ce": 1, "benchmark": 1,
                      "infra": 1, "federation": 1, "raw_cpu_time": 1}},
    ]),
    ("5. CERN-PROD CPU hours per year", [
        {"$match": {"site": "CERN-PROD"}},
        {"$group": {"_id": {"$dateToString": {"format": "%Y", "date": DATE}}, "cpu_hours": {"$sum": CPU}}},
        {"$sort": {"_id": 1}},
        {"$project": {"cpu_hours": ROUND}},
    ]),
    ("6. CPU hours per year and infra", [
        {"$group": {"_id": {"year": {"$dateToString": {"format": "%Y", "date": DATE}}, "infra": "$infra"},
                    "cpu_hours": {"$sum": CPU}}},
        # Two-key sort relies on dict order, which Python keeps and pymongo sends as-is
        {"$sort": {"_id.year": 1, "_id.infra": 1}},
        {"$project": {"cpu_hours": ROUND}},
    ]),
]
# -----------------------------------------------------------------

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
        # Unbuffered, so the file position stops right after the header;
        # a normal open() reads 8KB ahead and mongoimport would start mid-file
        with open(ds.csv_file, "rb", buffering=0) as f:
            f.readline()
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
            print(f"Deleting collection (aka database) {self.ds.database}")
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

    def queries(self):
        """ Run the representative queries and time each one"""
        self._admin_login()
        if not self._database_exists():
            print(f"Database {self.ds.database} does not exist")
            return
        coll = self.db[self.ds.table]
        with self.timer("queries"):
            for title, pipeline in QUERIES:
                start = time.perf_counter()
                rows = list(coll.aggregate(pipeline))  # list() runs the query; time it, not the printing
                print(f"\n== {title}  ({len(rows)} rows, {(time.perf_counter() - start) * 1000:.0f} ms)")
                for row in rows:
                    print(row)
        print("Done")