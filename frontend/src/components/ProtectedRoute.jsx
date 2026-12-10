// Hides a page from roles that may not see it. The server checks the role again on every request.
// Used by: App.jsx.
import React from 'react';
import {useAuth} from '../context/AuthContext';
export default function ProtectedRoute({roles,children}){const {session}=useAuth();return session&&roles.includes(session.user.role)?children:<p>Permission denied.</p>;}
