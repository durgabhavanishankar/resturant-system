import { request } from './api';
export const roles = ['owner','admin','manager','waiter','kitchen','cashier','staff'] as const;
export type Role = typeof roles[number];
export type Member = {id:string; user_id:string; full_name:string; role:Role; is_active:boolean; restaurant_id:string};
export type Restaurant = {id:string; name:string; is_active:boolean};
export type Page<T> = {items:T[]; page:number; total:number; total_pages:number; has_next:boolean; has_previous:boolean};
export type Invitation = {id:string; email:string; role:Role; status:string; expires_at:string};
export type Audit = {id:string; action:string; actor_user_id:string; created_at:string; previous_values:unknown; new_values:unknown};
export type Summary = {total_staff:number; active_staff:number; inactive_staff:number; pending_invitations:number};
export type Issued = {invitation:Invitation; token:string};
export const canManage = (actor:Role,target:Role) => target !== 'owner' && (actor === 'owner' || (actor === 'admin' && target !== 'admin'));
export async function api<T>(path:string, method='GET', body?:unknown):Promise<T> {
 const result=await request<{status:string; data:T}>(path,{method,...(body===undefined?{}:{body:JSON.stringify(body)})},true);
 if(result.status!=='success'||result.data===undefined) throw new Error('Unexpected API response.');
 return result.data;
}
export const base=(id:string)=>`/restaurants/${encodeURIComponent(id)}`;
