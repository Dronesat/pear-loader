from abc import ABC, abstractmethod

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

    @staticmethod
    def ensure(label, exists, create):
        """Run create() if the thing doesn't exist yet, printing what happened"""
        if exists:
            print(f"{label[0].upper()}{label[1:]} already exists")
        else:
            print(f"Creating {label}")
            create()