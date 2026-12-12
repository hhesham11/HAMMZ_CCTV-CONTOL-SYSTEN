// The only place that sends HTTP requests to the FastAPI server (Client–Server).
// Every services/*Api.js file builds on api() and download(). VITE_API_URL is set at build time (Docker).
const base = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8001';
export async function api(path, token, method='GET', body) {
  const headers = token ? {Authorization:`Bearer ${token}`} : {};
  if(body && !(body instanceof FormData)) {headers['Content-Type']='application/json'; body=JSON.stringify(body);}
  const response=await fetch(base+path,{method,headers,body});
  const data=await response.json().catch(()=>({detail:`Server returned ${response.status}`}));
  if(!response.ok) throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));
  return data;
}
export function upload(file, token, camera){const data=new FormData();data.append('file',file);if(camera)data.append('camera',camera);return api('/analyze',token,'POST',data);}  // FR-03: camera name

export async function download(path,token,name){
  const res=await fetch(base+path,{headers:{Authorization:`Bearer ${token}`}});
  if(!res.ok)throw Error(`Download failed (${res.status})`);
  const url=URL.createObjectURL(await res.blob());const a=document.createElement('a');a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
