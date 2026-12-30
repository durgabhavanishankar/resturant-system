import {request} from '@/lib/api';
export type Status='pending'|'preparing'|'ready'|'cancelled';
export type Item={id:string;name:string;quantity:number;instructions:string|null;variant:string|null;status:Status};
export type Ticket={id:string;order_id:string;station_id:string;status:Status;priority:number;created_at:string;items:Item[];number:string;table_id:string;table_number?:number|null;table_name?:string|null;order_status:string};
export type Station={id:string;name:string};
export const root=(id:string)=>`/restaurants/${encodeURIComponent(id)}/kitchen`;
export async function get<T>(path:string,signal?:AbortSignal){return (await request<{data:T}>(path,{signal},true)).data;}
export function nextStatus(status:Status){return status==='pending'?'preparing':status==='preparing'?'ready':null;}
export function canPrepare(role:string){return ['owner','admin','manager','kitchen'].includes(role);}
export function canManage(role:string){return ['owner','admin','manager'].includes(role);}
export function elapsed(created:string,now:number){return Math.max(0,Math.floor((now-Date.parse(created))/1000));}
export async function change(path:string,body:object){return request(path,{method:'PATCH',body:JSON.stringify(body)},true);}
