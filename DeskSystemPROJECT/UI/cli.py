import argparse
import getpass
import sys
from collections.abc import Sequence

from DeskSystemPROJECT.Domain.auth_service import AuthService
from DeskSystemPROJECT.Domain.errors import DomainError
from DeskSystemPROJECT.Domain.models import Role


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m DeskSystemPROJECT.main")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-user", help="Create an account; asks for the password.")
    create.add_argument("--role", required=True, choices=[role.value for role in Role])
    create.add_argument("--name", required=True)
    create.add_argument("--email", required=True)
    return parser


def run(argv: Sequence[str], auth_service: AuthService) -> int:
    args = _parser().parse_args(list(argv))
    # The password is never an argument, so it stays out of shell history and process lists.
    password = getpass.getpass("Password (8 to 128 characters): ")
    if password != getpass.getpass("Repeat password: "):
        print("Passwords differ. No account created.", file=sys.stderr)
        return 1
    try:
        user = auth_service.create_user(None, args.name, args.email, password, Role(args.role))
    except DomainError as error:
        print(f"{error.message} No account created.", file=sys.stderr)
        return 1
    print(f"Created {user.role.value} {user.email} (user_id {user.user_id}).")
    return 0
