import csv
import getpass
import os
from dataclasses import dataclass, field

@dataclass(frozen=True)
class Dataset:
    """What to load and where to put it"""
    csv_file: str = "data/egi-accounting.csv"
    table: str = "egi_table"
    database: str = "egi-accounting"
    user: str = field(default_factory=getpass.getuser) # Linux username

    def columns(self):
        """Return the CSV header row as a list of column names"""
        with open(self.csv_file, newline="") as f:
            return next(csv.reader(f))
        
    def file_size_mb(self):
        """Size of the CSV file in MB"""
        return os.path.getsize(self.csv_file) / 1024**2
