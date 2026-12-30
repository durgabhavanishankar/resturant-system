import {request} from '@/lib/api';
export type Order={id:string;order_number:string;table_id:string;table_label?:string|null;subtotal:string;currency:string};
export type Snapshot={currency:string;gstin:string|null;order_ids:string[];items:{id:string;name:string;quantity:number;unit_price:string;subtotal:string;tax_rate:string;discount:string}[];totals:Record<string,string|unknown>};
export type Bill={id:string;status:string;invoice_number:string|null;created_at:string;total:string;snapshot:Snapshot};
export type Page<T>={items:T[];has_more:boolean};
export type Settings={configured:boolean;inclusive:boolean|null;classification:string|null;tax_rate:string;item_rates:Record<string,string>;charge_rate:string|null;round_to_rupee:boolean};
export const billingRoot=(rid:string)=>`/restaurants/${encodeURIComponent(rid)}/billing`;
export const manager=(role:string)=>['owner','admin','manager'].includes(role);
export const allowed=(role:string)=>manager(role)||role==='cashier';
export async function billing<T>(path:string,method='GET',body?:object,signal?:AbortSignal){return (await request<{data:T}>(path,{method,signal,...(body?{body:JSON.stringify(body)}:{})},true)).data;}
export function amount(value:unknown){return typeof value==='string'?value:'—';}
