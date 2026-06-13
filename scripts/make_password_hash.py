from getpass import getpass

from passlib.context import CryptContext


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def main() -> None:
    password = getpass("Password: ")
    confirm = getpass("Confirm: ")
    if password != confirm:
        raise SystemExit("Passwords do not match.")
    print(pwd_context.hash(password))


if __name__ == "__main__":
    main()
