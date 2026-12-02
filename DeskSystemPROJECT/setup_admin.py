"""Bootstrap the first local administrator through the launcher's password prompt."""

import sys
from .accounts import setup_admin
from .Data.database import DatabaseError

if __name__ == "__main__":
    try:
        setup_admin(sys.argv[1])
    except (ValueError, DatabaseError) as error:
        sys.exit(str(error))
    print("Admin created. Start the app and sign in.")
