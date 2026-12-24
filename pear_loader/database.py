import time
import logging
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

# Next to the code, so logs land in the same place whichever folder you run from
LOG_DIR = Path(__file__).resolve().parent.parent / "logs"

# Shown before the queries run
QUESTIONS = [
    ("How many CPU hours did VO ATLAS use each month in 2023?", "Filter + group by month"),
    ("Which 10 VOs used the most CPU in total?", "Group + sort + limit (top-N)"),
    ("Total jobs per country in 2025?", "Filter by time range + group"),
    ("Show the records for site MWT2, VO ATLAS, month 2023-09", "Point lookup (uses the unique index)"),
    ("How has CERN-PROD's usage changed over the years?", "Filter one site + sort by time"),
    ("Grid vs Cloud usage per year?", "Group by two columns"),
]

class Database(ABC):
    """Common interface for every database the menu can work with"""
    name = "Database"

    def __init__(self, dataset):
        self.ds = dataset
    
    @abstractmethod
    def load(self):
        """Create the user, database and table if needed, then load the CSV"""

    @abstractmethod
    def delete(self):
        """Delete the table"""
    
    @abstractmethod
    def size(self):
        """Print the database size"""

    @abstractmethod
    def update(self):
        """Update record in the table"""

    @abstractmethod
    def queries(self):
        """Representative queries"""
    
    @staticmethod
    def show_questions():
        """Print w the representative queries ask, then wait so it can be read"""
        print("Representative queries:\n")
        for i, (question, kind) in enumerate(QUESTIONS, start=1):
            print(f"{i}. {question}\n   {kind}")
        # The result scroll the list off screen, so give the user a moment to read it first
        input("\nPress Enter to run them...")

    @staticmethod
    def ensure(label, exists, create):
        """Run create() if the thing doesn't exist yet, printing what happened"""
        if exists:
            print(f"{label[0].upper()}{label[1:]} already exists")
        else:
            print(f"Creating {label}")
            create()
    
    def choose_csv(self):
        """Ask which CSV file in the data folder to load, and use it from now on"""
        folder = Path(self.ds.csv_file).parent
        # Smallest first, so the original comes before the generated files.
        # A .partial.csv is a generator run that hasn't finished
        files = sorted((f for f in folder.glob("*.csv") if not f.name.endswith(".partial.csv")),
                       key=lambda f: f.stat().st_size)
        if not files:
            raise SystemExit(f"No CSV files in {folder}/")
        options = {str(i): f for i, f in enumerate(files, start=1)}
        for key, f in options.items():
            print(f"{key}. {f.name} ({f.stat().st_size / 1024**2:,.0f} MB)")
        choice = input("Choose a CSV file: ").strip()
        while choice not in options:
            choice = input(f"Please enter one of {', '.join(options)}: ").strip()
        # Dataset is frozen, so make a copy with the new file instead of changing it
        self.ds = replace(self.ds, csv_file=str(options[choice]))

    @property
    def log(self):
        """This database's logger, writing to logs/<name>.log"""
        logger = logging.getLogger(f"pear_loader.{self.name.lower()}")
        if not logger.handlers:  # setup only once, or every line gets written twice
            LOG_DIR.mkdir(exist_ok=True)
            handler = logging.FileHandler(LOG_DIR / f"{self.name.lower()}.log",encoding="utf-8")
            handler.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
            logger.propagate = False # Keep these lines out of any other logging setup
        return logger

    @contextmanager
    def timer(self, label):
        """Time the with-block, print it and add it to this database's log file"""
        ds = self.ds
        size_mb = ds.file_size_mb()
        start = time.perf_counter()
        try:
            yield
        except BaseException as e:
            # Record failed or interrupted loads too, then let the error carry on
            self.log.error("%s, %s, file size: %.2fMB, time: %.2fs, failed: %s",
                           label, ds.csv_file, size_mb, time.perf_counter() - start, type(e).__name__)
            raise
        elapsed = time.perf_counter() - start
        print(f"{self.name} {label} took {elapsed:.2f} s")
        self.log.info("%s, %s, file size: %.2fMB, time: %.2fs", label, ds.csv_file, size_mb, elapsed)