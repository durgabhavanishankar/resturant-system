import {createClient} from '@/lib/supabase/client';
import {download} from '@/lib/finance';
export const reports=['overview','sales','revenue','orders','payments','refunds','reconciliation','outstanding','menu','categories','staff','staff-orders','tables','table-turnover','kitchen'] as const;
export type Report=typeof reports[number];
export type Row=Record<string,string|number|null>;
export type Data={timezone:string;items?:Row[];has_more?:boolean;sales?:Row[];collections?:Row[];orders?:Row[];outstanding?:Row[]};
export function path(rid:string,report:Report,start:string,end:string,offset=0,grain='total',csv=false){
 const days=(Date.parse(end)-Date.parse(start))/86400000;
 if(!rid||!/^\d{4}-\d{2}-\d{2}$/.test(start)||!/^\d{4}-\d{2}-\d{2}$/.test(end)||!Number.isFinite(days)||days<0||days>365)throw Error('Choose a valid date range of at most 366 days.');
 return `/restaurants/${encodeURIComponent(rid)}/analytics/${report}?`+new URLSearchParams({start,end,offset:String(offset),limit:'50',grain:['sales','revenue'].includes(report)?grain:'total',export:String(csv)});
}
export async function csvExport(endpoint:string,name:string){const {data:{session},error}=await createClient().auth.getSession();if(error||!session?.access_token)throw Error('Authentication required');const base=process.env.NEXT_PUBLIC_API_URL||'http://127.0.0.1:8000/api/v1';const r=await fetch(base.replace(/\/$/,'')+endpoint,{headers:{Authorization:`Bearer ${session.access_token}`,Accept:'text/csv'},cache:'no-store',signal:AbortSignal.timeout(60000)});if(!r.ok||!r.headers.get('content-type')?.includes('text/csv'))throw Error(`Export failed (${r.status})`);download(await r.blob(),name+'.csv');}
