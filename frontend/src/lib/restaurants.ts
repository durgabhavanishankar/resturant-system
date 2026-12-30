import { request } from './api';
export const days = ['monday','tuesday','wednesday','thursday','friday','saturday','sunday'] as const;
export type Day = typeof days[number];
export type Interval = {opens_at:string;closes_at:string;closes_next_day:boolean};
export type Week = Record<Day,{is_closed:boolean;intervals:Interval[]}>;
export type Profile = {name:string;description:string|null;email:string|null;phone:string|null;address_line_1:string|null;address_line_2:string|null;city:string|null;state:string|null;postal_code:string|null;country:string;currency:string;timezone:string;gstin:string|null;logo_url:string|null};
export type Restaurant = Profile & {id:string;slug:string;is_active:boolean;created_at:string;updated_at:string};
export type Settings = Pick<Profile,'country'|'currency'|'timezone'|'gstin'> & {tax_enabled:boolean;tax_rate:string|number};
export type Membership = {role:string;is_active:boolean};
export type Page = {items:Restaurant[];page:number;total:number;has_next:boolean;has_previous:boolean};
export type Summary = {total_restaurants:number;active_restaurants:number;inactive_restaurants:number};
export const emptyProfile:Profile={name:'',description:null,email:null,phone:null,address_line_1:null,address_line_2:null,city:null,state:null,postal_code:null,country:'IN',currency:'INR',timezone:'Asia/Kolkata',gstin:null,logo_url:null};
export const root=(id:string)=>'/restaurants/'+encodeURIComponent(id);
export async function restaurantApi<T>(path:string,method='GET',body?:unknown):Promise<T>{const r=await request<{status:string;data:T}>(path,{method,...(body===undefined?{}:{body:JSON.stringify(body)})},true);if(r.status!=='success'||r.data===undefined)throw new Error('Unexpected API response.');return r.data;}

export function emptyWeek(): Week {
  return {
    monday: {
      is_closed: true,
      intervals: [],
    },
    tuesday: {
      is_closed: true,
      intervals: [],
    },
    wednesday: {
      is_closed: true,
      intervals: [],
    },
    thursday: {
      is_closed: true,
      intervals: [],
    },
    friday: {
      is_closed: true,
      intervals: [],
    },
    saturday: {
      is_closed: true,
      intervals: [],
    },
    sunday: {
      is_closed: true,
      intervals: [],
    },
  };
}

export function validateWeek(week:Week):void{const ranges:{start:number;end:number;day:Day}[]=[];const mins=(v:string)=>{if(!/^([01]\d|2[0-3]):[0-5]\d$/.test(v))throw new Error('Enter valid opening and closing times.');return Number(v.slice(0,2))*60+Number(v.slice(3));};days.forEach((day,i)=>{const d=week[day];if(d.is_closed?d.intervals.length!==0:d.intervals.length<1||d.intervals.length>12)throw new Error(`${day}: invalid number of intervals.`);for(const v of d.intervals){const start=mins(v.opens_at),end=mins(v.closes_at)+(v.closes_next_day?1440:0),duration=end-start;if(duration<=0||duration>1440||(duration===1440&&start!==0))throw new Error(`${day}: invalid interval duration.`);ranges.push({start:i*1440+start,end:i*1440+end,day});}});const all=[...ranges,...ranges.map(r=>({...r,start:r.start+10080,end:r.end+10080}))].sort((a,b)=>a.start-b.start);for(let i=1;i<all.length;i++)if(all[i].start<all[i-1].end)throw new Error(`Operating hours overlap near ${all[i].day}.`);}
export function validateProfile(p:Profile){if(!p.name||p.name.trim().length<2)throw new Error('Restaurant name requires at least two characters.');if(p.phone&&!/^\+[1-9]\d{6,14}$/.test(p.phone))throw new Error('Use international phone format, e.g. +919876543210.');validateRegion(p);if(p.logo_url){const u=new URL(p.logo_url);if(!['http:','https:'].includes(u.protocol)||u.username||u.password)throw new Error('Enter a valid HTTP(S) logo URL without credentials.');}}
export function validateRegion(p:Pick<Profile,'country'|'currency'|'timezone'|'gstin'>){if(!p.country||!p.currency||!p.timezone||!/^[A-Z]{2}$/.test(p.country)||!/^[A-Z]{3}$/.test(p.currency))throw new Error('Use uppercase ISO country and currency codes.');try{new Intl.DateTimeFormat('en',{timeZone:p.timezone});}catch{throw new Error('Enter a valid IANA timezone.');}if(p.gstin&&!/^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(p.gstin))throw new Error('Enter a valid GSTIN format.');}
