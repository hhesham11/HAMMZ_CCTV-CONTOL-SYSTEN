// Keeps the signed-in session (token + user) for the whole app. signIn/signOut call services/authApi.js.
// Used by: main.jsx (provider) and every page through useAuth().
import React,{createContext,useContext,useState} from 'react';
import {login,logout} from '../services/authApi';
const Context=createContext();
export const useAuth=()=>useContext(Context);
export function AuthProvider({children}){
 const [session,setSession]=useState(null);
 async function signIn(name,password){setSession(await login(name,password));}
 async function signOut(){try{await logout(session.token);}finally{setSession(null);}}
 return <Context.Provider value={{session,signIn,signOut}}>{children}</Context.Provider>;
}
