import os

from pear_loader.dataset import Dataset
from pear_loader.mongo_db import MongoDB
from pear_loader.postgres_db import PostgresDB
from synthetic import generate, preview

class Menu:
    def __init__(self, databases, tools):
        # Number the databases 1, 2, ... in the order given, then the tools after them
        self.databases = {str(i): db for i, db in enumerate(databases, start=1)}
        self.tools = {str(i): tool for i, tool in enumerate(tools, start=len(databases) + 1)}
    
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
            for key, (name, _) in self.tools.items():
                print(f"{key}. {name}")
            print("0. Exit")
            choice = self.ask_choice([*self.databases, *self.tools, "0"])

            if choice == "0":
                print("Bye")
                break
            if choice in self.databases:
                self._db_menu(self.databases[choice])
            else:
                self._run_tool(*self.tools[choice])

    def _run_tool(self, name, run):
        """Run one tool, then wait so its output can be read"""
        os.system("clear")
        print(f"=== {name} ===")
        try:
            run()
        except SystemExit as e:
            print(e) # e.g. no generated files yet: back to menu instead of quitting
        input("\nPress Enter to continue...")
        
    def _db_menu(self, db):
        """Sub-menu for one database"""
        actions = {"1": db.load, "2": db.delete, "3": db.size, "4": db.update, "5": db.queries}
        while True:
            os.system("clear")
            print(f"=== {db.name} ===")
            print("1. Load to", db.name)
            print("2. Delete table")
            print("3. Database size")
            print("4. Update records")
            print("5. Representative queries")
            print("0. BACK")
            choice = self.ask_choice([*actions, "0"])

            if choice == "0":
                return
            actions[choice]()
            input("\nPress Enter to continue...")

if __name__ == "__main__":
    dataset = Dataset()
    tools = [("Generate synthetic data", generate.main), ("View synthetic data", preview.main)]
    Menu([PostgresDB(dataset), MongoDB(dataset)],tools).run()