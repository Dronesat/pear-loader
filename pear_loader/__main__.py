import os

from pear_loader.dataset import Dataset
from pear_loader.mongo_db import MongoDB
from pear_loader.postgres_db import PostgresDB

class Menu:
    def __init__(self, databases):
        # Number the databases 1, 2, ... in the order given
        self.databases = {str(i): db for i, db in enumerate(databases, start=1)}
    
    @staticmethod
    def ask_choice(valid):
        """Keep asking until the user types one of the valid options"""
        choice = input("Choose an option: ").strip()
        while choice not in valid:
            choice = input(f"Please enter one of {', '.join(valid)}: ").strip()
        return choice
    
    def run(self):
        """Main menu"""
        while True:
            os.system("clear")
            print("=== EGI Accounting CSV-Databases Loader ===")
            for key, db in self.databases.items():
                print(f"{key}. {db.name}")
            print("0. Exit")
            choice = self.ask_choice([*self.databases, "0"])

            if choice == "0":
                print("Bye")
                break
            self._db_menu(self.databases[choice])
        
    def _db_menu(self, db):
        """Sub-menu for one database"""
        actions = {"1": db.load, "2": db.delete, "3": db.size}
        while True:
            os.system("clear")
            print(f"=== {db.name} ===")
            print("1. Load to", db.name)
            print("2. Delete table")
            print("3. Database size")
            print("0. Back")
            choice = self.ask_choice([*actions, "0"])

            if choice == "0":
                return
            actions[choice]()
            input("\nPress Enter to continue...")

if __name__ == "__main__":
    dataset = Dataset()
    Menu([PostgresDB(dataset), MongoDB(dataset)]).run()