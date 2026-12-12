// Client side of the User Management service: sign in / sign out. Used by: context/AuthContext.jsx.
import {api} from './api';
export const login=(username,password)=>api('/auth/login',null,'POST',{username,password});
export const logout=token=>api('/auth/logout',token,'POST');
