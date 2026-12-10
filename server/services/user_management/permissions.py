# Role checks used by every controller: each route declares operator, admin or auditor access.
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer

bearer = HTTPBearer(auto_error=False)
def current_user(request: Request, credentials=Depends(bearer)):
    user = request.app.state.users.current(credentials.credentials) if credentials else None
    if not user: raise HTTPException(401, 'Login required', headers={'WWW-Authenticate':'Bearer'})
    return user

def require_roles(*roles):
    def check(user=Depends(current_user)):
        if user['role'] not in roles: raise HTTPException(403, 'Permission denied')
        return user
    return check

operator = require_roles('operator','administrator')
admin = require_roles('administrator')
auditor = require_roles('auditor','administrator')
