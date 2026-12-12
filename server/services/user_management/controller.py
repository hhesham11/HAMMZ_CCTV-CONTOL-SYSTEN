# User Management service — Controller layer: sign in/out and user administration (administrator).
# Called by: frontend services/authApi.js and services/userApi.js.
from fastapi import APIRouter, Depends, HTTPException, Request
from .models import Login, UserCreate, UserUpdate, PasswordReset
from .permissions import current_user, admin, bearer

router = APIRouter()
@router.post('/auth/login')
def login(data: Login, request: Request):
    result = request.app.state.users.login(data.username, data.password)
    request.app.state.audit.record(data.username, "LOGIN", "SUCCESS" if result else "FAILED")
    if result is None: raise HTTPException(401, 'Invalid credentials')
    return result
@router.get('/auth/me')
def me(user=Depends(current_user)): return user
@router.post('/auth/logout')
def logout(request: Request, credentials=Depends(bearer)):
    if credentials: request.app.state.users.logout(credentials.credentials)
    return {'status':'ok'}
@router.get('/users', dependencies=[Depends(admin)])
def users(request: Request): return request.app.state.users.list_users()
@router.post('/users', dependencies=[Depends(admin)])
def create(data: UserCreate, request: Request):
    try: return request.app.state.users.create(**data.model_dump())
    except ValueError as e: raise HTTPException(409, str(e))
@router.patch('/users/{username}/password', dependencies=[Depends(admin)])
def reset_password(username: str, data: PasswordReset, request: Request):
    try: return request.app.state.users.reset_password(username, data.password)
    except KeyError: raise HTTPException(404, 'User not found')
@router.patch('/users/{username}', dependencies=[Depends(admin)])
def update(username: str, data: UserUpdate, request: Request):
    try: return request.app.state.users.update(username, **data.model_dump())
    except KeyError: raise HTTPException(404, 'User not found')
    except ValueError as e: raise HTTPException(409, str(e))
