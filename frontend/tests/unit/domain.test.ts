import { describe,it,expect,vi } from 'vitest';
import { days,emptyWeek,emptyProfile,validateProfile,validateWeek,restaurantApi,root } from '@/lib/restaurants';
import { roles,canManage,api,base } from '@/lib/staff';
import { request } from '@/lib/api';
vi.mock('@/lib/api',()=>({request:vi.fn()}));
const interval=(opens_at:string,closes_at:string,closes_next_day=false)=>({opens_at,closes_at,closes_next_day});
describe('weekly hours',()=>{
 it('creates independent closed days',()=>{const w=emptyWeek();expect(Object.keys(w)).toEqual(days);for(const d of days)expect(w[d]).toEqual({is_closed:true,intervals:[]});w.monday.intervals.push(interval('09:00','10:00'));expect(emptyWeek().monday.intervals).toEqual([]);expect(w.tuesday.intervals).toEqual([]);});
 it('accepts closed week',()=>expect(()=>validateWeek(emptyWeek())).not.toThrow());
 it.each([['09:00','15:00',false],['20:00','02:00',true],['00:00','00:00',true]] as const)('accepts %s to %s',(a,b,c)=>{const w=emptyWeek();w.monday={is_closed:false,intervals:[interval(a,b,c)]};expect(()=>validateWeek(w)).not.toThrow();});
 it.each([['24:00','15:00',false],['09:00','09:00',false],['20:00','02:00',false],['09:00','10:00',true],['09:00','09:00',true]] as const)('rejects invalid interval %s %s',(a,b,c)=>{const w=emptyWeek();w.monday={is_closed:false,intervals:[interval(a,b,c)]};expect(()=>validateWeek(w)).toThrow();});
 it('accepts split shifts',()=>{const w=emptyWeek();w.monday={is_closed:false,intervals:[interval('09:00','15:00'),interval('18:00','23:00')]};expect(()=>validateWeek(w)).not.toThrow();});
 it('rejects overlap across week boundary',()=>{const w=emptyWeek();w.sunday={is_closed:false,intervals:[interval('20:00','02:00',true)]};w.monday={is_closed:false,intervals:[interval('01:00','03:00')]};expect(()=>validateWeek(w)).toThrow(/overlap/);});
 it('rejects same day overlap',()=>{const w=emptyWeek();w.monday={is_closed:false,intervals:[interval('09:00','18:00'),interval('14:00','22:00')]};expect(()=>validateWeek(w)).toThrow(/overlap/);});
 it('rejects open day without intervals',()=>{const w=emptyWeek();w.monday.is_closed=false;expect(()=>validateWeek(w)).toThrow();});
});
describe('profile',()=>{const p={...emptyProfile,name:'Test Restaurant'};it('accepts defaults',()=>expect(()=>validateProfile(p)).not.toThrow());it.each([{name:'A'},{phone:'12345'},{country:'india'},{currency:'XX'},{timezone:'Invalid/Zone'},{gstin:'ABC123'},{logo_url:'ftp://example.com'},{logo_url:'https://user:pass@example.com'}])('rejects %j',patch=>expect(()=>validateProfile({...p,...patch})).toThrow());});
describe('role matrix',()=>{for(const actor of roles)for(const target of roles)it(`${actor} -> ${target}`,()=>expect(canManage(actor,target)).toBe(target!=='owner'&&(actor==='owner'||(actor==='admin'&&['manager','waiter','kitchen','cashier','staff'].includes(target)))));});
describe('API wrappers',()=>{it.each([restaurantApi,api])('unwraps success',async fn=>{vi.mocked(request).mockResolvedValueOnce({status:'success',data:{id:'r'}});expect(await fn('/restaurants','POST',{name:'Test'})).toEqual({id:'r'});expect(request).toHaveBeenLastCalledWith('/restaurants',{method:'POST',body:'{"name":"Test"}'},true);});it.each([restaurantApi,api])('rejects malformed envelope',async fn=>{vi.mocked(request).mockResolvedValueOnce({status:'success'});await expect(fn('/restaurants')).rejects.toThrow('Unexpected API response');});it('encodes path segments',()=>{expect(root('a/b')).toBe('/restaurants/a%2Fb');expect(base('a/b')).toBe('/restaurants/a%2Fb');});});
