import csv
import getpass
from dataclasses import dataclass, field

@dataclass(frozen=True)
class Dataset:
    """What to load and where to put it"""
    csv_file: str = "egi-accounting.csv"
    table: str = "egi_table"
    database: str = "egi-accounting"
    user: str = field(default_factory=getpass.getuser) # Linux username

    def columns(self):
        """Return the CSV header row as a list of column names"""
        with open(self.csv_file, newline="") as f:
            return next(csv.reader(f))
