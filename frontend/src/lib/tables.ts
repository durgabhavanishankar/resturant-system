import { request } from './api';
export type Draft = {table_number:number;capacity:number;table_name:string|null;section:string|null};
export type Table = Draft & {id:string;restaurant_id:string;is_active:boolean;qr_version:number;qr_rotated_at:string|null;created_at:string;updated_at:string};
export type Page<T> = {items:T[];page:number;total:number;has_next:boolean;has_previous:boolean};
export type QR = {table_id:string;qr_token:string;qr_version:number;customer_path:string;qr_rotated_at:string|null};
export type Summary = {total_tables:number;active_tables:number;inactive_tables:number};
export const tableRoot=(id:string)=>'/restaurants/'+encodeURIComponent(id)+'/tables';
export async function tableApi<T>(path:string,method='GET',body?:unknown,auth=true):Promise<T>{const r=await request<{status:string;data:T}>(path,{method,...(body===undefined?{}:{body:JSON.stringify(body)})},auth);if(r.status!=='success'||r.data==null)throw new Error('Unexpected API response');return r.data;}
export function customerUrl(qr:QR,origin:string){if(!/^[A-Za-z0-9_-]{43}$/.test(qr.qr_token)||qr.customer_path!=='/order/'+qr.qr_token)throw new Error('Invalid QR response');const u=new URL(origin);if(!['http:','https:'].includes(u.protocol)||u.username||u.password||u.pathname!=='/'||u.search||u.hash)throw new Error('Invalid customer origin');return new URL(qr.customer_path,u.origin).href;}
export function permissions(role:string,active:boolean){return {view:['owner','admin','manager','waiter','cashier'].includes(role),edit:active&&['owner','admin','manager'].includes(role),rotate:active&&['owner','admin'].includes(role),qr:['owner','admin','manager'].includes(role)};}
