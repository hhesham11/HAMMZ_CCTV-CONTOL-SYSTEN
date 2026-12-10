# User Management service — request shapes; FastAPI checks them before the controller runs.
from typing import Literal
from pydantic import BaseModel, Field

Role = Literal['operator', 'administrator', 'auditor']
class Login(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=128)
class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=60, pattern=r'^[a-zA-Z0-9_.-]+$')
    password: str = Field(min_length=10, max_length=128)
    role: Role
class PasswordReset(BaseModel):
    password: str = Field(min_length=10, max_length=128)
class UserUpdate(BaseModel):
    role: Role
    active: bool
