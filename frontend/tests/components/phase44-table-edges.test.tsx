
import {beforeEach,it,expect,vi} from 'vitest';
import {render,screen,fireEvent,waitFor} from '@testing-library/react';
import TablesPage from '@/app/dashboard/tables/page';
const {request,qr}=vi.hoisted(()=>({request:vi.fn(),qr:vi.fn()}));
vi.mock('@/lib/api',()=>({request}));
vi.mock('qrcode',()=>({default:{toDataURL:qr}}));
vi.mock('next/navigation',()=>({useParams:()=>({token:'A'.repeat(43)})}));
const root='/restaurants/r1/tables';
const token='A'.repeat(43);
const table={id:'t1',restaurant_id:'r1',table_number:1,table_name:'Test table',capacity:4,section:'Indoor',is_active:true,qr_version:1};
const page=(items:unknown[])=>({items,page:1,total:items.length,has_next:false,has_previous:false});
const ok=(data:unknown)=>({status:'success',data});
let role:string;
let fail:boolean;
beforeEach(()=>{role='owner';fail=false;request.mockReset();qr.mockReset();qr.mockResolvedValue('data:image/png;base64,AAAA');request.mockImplementation(async(path:string,options:{method:string})=>{
 if(path.startsWith('/restaurants?'))return ok(page([{id:'r1',name:'Test restaurant',is_active:true}]));
 if(path.endsWith('/membership'))return ok({role,is_active:true});
 if(path.endsWith('/summary'))return ok({total_tables:1,active_tables:1,inactive_tables:0});
 if(path.startsWith(root+'?')){if(fail)throw new Error('Service unavailable');return ok(page([table]));}
 if(path.endsWith('/qr')||path.endsWith('/rotate'))return ok({table_id:'t1',qr_token:token,customer_path:'/order/'+token,qr_version:1});
 if(path.startsWith('/public/tables/')){if(fail)throw new Error('Unavailable');return ok({restaurant_name:'Test restaurant',table_number:1,table_name:'Test table'});}
 if(options.method==='POST'||options.method==='PATCH')return ok(table);
 throw new Error('Unexpected request '+path);
});});
const click=(name:string)=>fireEvent.click(screen.getByRole('button',{name}));
async function open(){render(<TablesPage/>);await screen.findByRole('option',{name:'Test restaurant'});fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:'r1'}});}
async function ready(){await open();await screen.findByRole('heading',{name:'Test table'});}
function change(label:string,value:string){fireEvent.change(screen.getByLabelText(label),{target:{value}});}
it('deactivates table after confirmation',async()=>{vi.spyOn(window,'confirm').mockReturnValue(true);await ready();click('Deactivate');await waitFor(()=>expect(request).toHaveBeenCalledWith(root+'/t1/status',{method:'PATCH',body:JSON.stringify({is_active:false})},true));await screen.findByRole('heading',{name:'Test table'});});
it('rotates QR after confirmation',async()=>{vi.spyOn(window,'confirm').mockReturnValue(true);await ready();click('Rotate QR');await screen.findByAltText('Scannable table QR code');expect(request).toHaveBeenCalledWith(root+'/t1/qr/rotate',{method:'POST'},true);});
it('rejects bulk table range overflow',async()=>{await ready();click('Bulk create');change('Starting table number','999999');change('Quantity','2');click('Save');expect(await screen.findByRole('alert')).toHaveTextContent('Invalid table number');expect(request.mock.calls.some(([,o])=>o.method==='POST')).toBe(false);click('Cancel');expect(screen.queryByRole('heading',{name:'Bulk create tables'})).toBeNull();});
it('denies kitchen access',async()=>{role='kitchen';await open();expect(await screen.findByRole('alert')).toHaveTextContent('Table access denied');expect(screen.queryByRole('button',{name:'+ Add table'})).toBeNull();});
it('filters inactive tables',async()=>{await ready();change('Status','inactive');await waitFor(()=>expect(request).toHaveBeenCalledWith(root+'?page=1&limit=20&status=inactive&search=',{method:'GET'},true));});
it('handles blocked print popup and closes QR',async()=>{const popup=vi.spyOn(window,'open').mockReturnValue(null);await ready();click('View QR');await screen.findByAltText('Scannable table QR code');click('Print card');expect(popup).toHaveBeenCalled();click('Close QR');expect(screen.queryByAltText('Scannable table QR code')).toBeNull();});
it('copies customer URL',async()=>{const writeText=vi.fn().mockResolvedValue(undefined);const old=Object.getOwnPropertyDescriptor(navigator,'clipboard');Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText}});try{await ready();click('View QR');await screen.findByAltText('Scannable table QR code');click('Copy URL');await screen.findByText('URL copied.');expect(writeText).toHaveBeenCalledWith(expect.stringContaining('/order/'+token));}finally{if(old)Object.defineProperty(navigator,'clipboard',old);else Reflect.deleteProperty(navigator,'clipboard');}});
