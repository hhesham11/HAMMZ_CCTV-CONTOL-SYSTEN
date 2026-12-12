// Audit page: read-only activity log from the Audit Logging service (GET /audit/logs). Auditor and administrator.
// Used by: App.jsx.
import React,{useEffect,useState} from 'react';
import {api} from '../services/api';
import {useAuth} from '../context/AuthContext';
export default function Audit(){const {session}=useAuth();const [rows,setRows]=useState([]),[error,setError]=useState('');async function load(){try{setRows(await api('/audit/logs',session.token));setError('');}catch(e){setError(e.message);}}useEffect(()=>{load();const t=setInterval(load,5000);return()=>clearInterval(t);},[session.token]);return <><h1>Audit logs</h1><p>Read-only system activity history.</p><section className="panel"><button onClick={load}>Refresh</button>{error&&<p className="error">{error}</p>}<table><thead><tr><th>Time</th><th>User</th><th>Action</th><th>Status</th></tr></thead><tbody>{rows.map(a=><tr key={a.id}><td>{new Date(a.created).toLocaleString()}</td><td>{a.actor}</td><td>{a.action}</td><td>{a.status}</td></tr>)}</tbody></table>{!rows.length&&<p>No activity recorded.</p>}</section></>}
