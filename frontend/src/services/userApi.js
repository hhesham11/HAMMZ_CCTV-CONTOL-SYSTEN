// Client side of the User Management service. Used by: pages/UserManagement.jsx.
import {api} from './api';
export const users=token=>api('/users',token);
export const createUser=(data,token)=>api('/users',token,'POST',data);
export const resetPassword=(name,password,token)=>api(`/users/${encodeURIComponent(name)}/password`,token,'PATCH',{password});
export const updateUser=(name,data,token)=>api(`/users/${encodeURIComponent(name)}`,token,'PATCH',data);
