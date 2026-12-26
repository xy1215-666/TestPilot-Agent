"""Create the first mentor account without storing a plaintext password."""
import getpass
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from testpilot.db import connect, initialize_database
from testpilot.auth_service import create_mentor

database = os.getenv("TESTPILOT_DB", "data/testpilot_v02.db")
username = input("Mentor username: ").strip()
password = getpass.getpass("Mentor password: ")
initialize_database(database)
with connect(database) as connection:
    create_mentor(connection, username, password)
print("Mentor account created")
