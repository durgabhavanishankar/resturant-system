import { billing } from '@/lib/billing';
import { createClient } from '@/lib/supabase/client';
export const methods = ['cash','upi','debit_card','credit_card','bank_transfer'] as const;
export type Method = typeof methods[number];
export type Row = Record<string,string|number|null>;
export type Page = {items:Row[];has_more:boolean;timezone?:string};
export const paymentRoot = (rid:string) => `/restaurants/${encodeURIComponent(rid)}/payments`;
export function cents(value:string):bigint {
  if (!/^\d{1,12}(\.\d{1,2})?$/.test(value)) throw Error('Enter a valid amount with at most two decimal places.');
  const [whole,fraction=''] = value.split('.');
  return BigInt(whole)*BigInt(100)+BigInt(fraction.padEnd(2,'0'));
}
export function decimal(value:bigint){return `${value/BigInt(100)}.${(value%BigInt(100)).toString().padStart(2,'0')}`;}
export function paymentBody(method:Method, amount:string, cash:string, reference:string, outstanding:string, key:string){
  const n=cents(amount); if(n<=BigInt(0)||n>cents(outstanding)) throw Error('Amount exceeds balance or is zero.');
  if(method==='cash'&&cents(cash)<n) throw Error('Cash received is insufficient.');
  if(method!=='cash'&&(!reference.trim()||reference.trim().length>128)) throw Error('Enter a transaction reference.');
  return {method,amount:decimal(n),cash_received:method==='cash'?decimal(cents(cash)):null,reference:method==='cash'?null:reference.trim(),idempotency_key:key};
}
export function refundBody(amount:string, remaining:string, method:string, reason:string, reference:string,key:string){
  const n=cents(amount);if(n<=BigInt(0)||n>cents(remaining))throw Error('Invalid refundable amount.');
  if(!reason.trim()||reason.trim().length>500)throw Error('Enter a refund reason.');
  if(method!=='cash'&&(!reference.trim()||reference.trim().length>128))throw Error('Enter a refund reference.');
  return {amount:decimal(n),reason:reason.trim(),reference:method==='cash'?null:reference.trim(),idempotency_key:key};
}
export function localDay(zone:string){const parts=new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());return ['year','month','day'].map(k=>parts.find(p=>p.type===k)?.value).join('-');}
export function query(values:Record<string,string|number>){return new URLSearchParams(Object.entries(values).filter(([,v])=>v!=='').map(([k,v])=>[k,String(v)])).toString();}
export function download(blob:Blob,name:string){const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
export async function receipt(path:string,paper:string){const r=await billing<{filename:string;base64:string}>(`${path}/receipt?paper=${paper}`);download(new Blob([Uint8Array.from(atob(r.base64),c=>c.charCodeAt(0))],{type:'application/pdf'}),r.filename);}
export async function exportCsv(path:string){const {data:{session},error}=await createClient().auth.getSession();if(error||!session?.access_token)throw Error('Authentication required.');const base=process.env.NEXT_PUBLIC_API_URL||'http://127.0.0.1:8000/api/v1';const r=await fetch(base.replace(/\/$/,'')+path,{headers:{Authorization:`Bearer ${session.access_token}`,Accept:'text/csv'},cache:'no-store',signal:AbortSignal.timeout(60000)});if(!r.ok)throw Error(`Export failed (${r.status}). Narrow dates or check permissions.`);if(!r.headers.get('content-type')?.includes('text/csv'))throw Error('Unexpected export format.');download(await r.blob(),'reconciliation.csv');}
