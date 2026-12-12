// Client side of the Person Detection service (GET /persons/{video_id}). Not used by a page yet.
import {api} from './api';
export const persons=(id,token)=>api(`/persons/${id}`,token);
