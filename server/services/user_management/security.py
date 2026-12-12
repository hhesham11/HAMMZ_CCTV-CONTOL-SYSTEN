# Password hashing (Argon2) and session tokens. Called by: UserService.
import secrets
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

hasher = PasswordHasher()

def hash_password(password):
    return hasher.hash(password)

def check_password(encoded, password):
    try:
        return hasher.verify(encoded, password)
    except VerificationError:
        return False

def new_token():
    return secrets.token_urlsafe(32)
