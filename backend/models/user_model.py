import bcrypt
from utils.db import connect_db


def _users_col():
    db = connect_db()
    return db["users"]


def create_user(username: str, password: str):
    """
    Create a new user.  Returns the inserted document id on success,
    or None if the username already exists.
    """
    col = _users_col()
    if col.find_one({"username": username}):
        return None                          # duplicate

    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    result = col.insert_one({
        "username": username,
        "password": hashed,
    })
    return str(result.inserted_id)


def authenticate_user(username: str, password: str):
    """
    Verify credentials.  Returns the user document on success, else None.
    """
    col  = _users_col()
    user = col.find_one({"username": username})
    if not user:
        return None

    if bcrypt.checkpw(password.encode("utf-8"), user["password"]):
        return user
    return None
