import {act,render,screen,fireEvent,waitFor} from '@testing-library/react';
import {vi,test,expect,beforeEach} from 'vitest';
import Page from '@/app/dashboard/payments/page';
import {billing} from '@/lib/billing';
import {ApiError} from '@/lib/api';
vi.mock('@/lib/billing',async(original)=>({...await original<typeof import('@/lib/billing')>(),billing:vi.fn()}));
vi.mock('@/lib/supabase/client',()=>({createClient:()=>({auth:{getSession:async()=>({data:{session:{access_token:'test-token'}},error:null})}})}));
const api=vi.mocked(billing);
let fail=false;
let paid=0;
function setup(role='owner',active=true){
 api.mockImplementation(async(path,method,body)=>{
  if(path.startsWith('/restaurants?'))return {items:[{id:'a',name:'Alpha',timezone:'Asia/Kolkata'},{id:'b',name:'Beta',timezone:'UTC'}],total:2};
  if(path.endsWith('/membership'))return {role,is_active:active};
  if(method==='POST'){
   if(fail){fail=false;throw new ApiError('Network unavailable',503);}
   if(path.includes('/bills/'))paid+=Number((body as {amount:string}).amount);
   return {};
  }
  if(path.includes('/allocation'))return {outstanding:(100-paid).toFixed(2),paid:paid.toFixed(2)};
  if(path.includes('/refundable'))return {refundable:'30.00'};
  if(path.includes('/receipt?'))return {filename:'receipt.pdf',base64:'JVBERg=='};
  if(path.includes('/bills/')&&path.includes('/transactions?'))return [];
  if(path.includes('/transactions/')&&path.includes('/refunds?'))return {items:[],has_more:false};
  if(path.includes('/reconciliation/'))return {items:[{currency:'INR',net:'90.00'}],has_more:false};
  if(path.includes('/billing/bills?'))return {items:[{id:'bill',invoice_number:path.includes('/b/')?'BETA-1':'ALPHA-1'}],has_more:!path.includes('offset=50')};
  if(path.includes('/transactions?'))return {items:[{id:'pay',method:'upi',reference:'PAY-REF'}],has_more:false};
  if(path.includes('/refunds?'))return {items:[],has_more:false};
  throw Error('Unexpected mocked path: '+path);
 });
 render(<Page/>);
}
beforeEach(()=>{api.mockReset();fail=false;paid=0;});
async function select(id='a'){await screen.findByRole('option',{name:'Alpha'});fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:id}});}
async function ready(role='owner'){setup(role);await select();await screen.findByText('ALPHA-1');}
async function invoice(){await ready();fireEvent.click(screen.getByRole('button',{name:'Select'}));await screen.findByRole('heading',{name:'Selected invoice'});}
function fill(label:string,value:string){fireEvent.change(screen.getByLabelText(label),{target:{value}});}
function posts(){return api.mock.calls.filter(c=>c[1]==='POST');}
async function transaction(role='owner'){await ready(role);fireEvent.click(screen.getByRole('button',{name:'transactions'}));await screen.findByText('PAY-REF');fireEvent.click(screen.getByRole('button',{name:'Select'}));await screen.findByRole('heading',{name:'Selected payment'});}
test.each(['owner','admin','manager','cashier'])('allows %s',async role=>{await ready(role);expect(screen.getByRole('button',{name:'collections'})).toBeEnabled();});
test.each(['waiter','kitchen','staff'])('denies %s',async role=>{setup(role);await screen.findByRole('option',{name:'Alpha'});await act(async()=>{fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:'a'}});});expect(await screen.findByRole('alert')).toHaveTextContent('Financial access denied');expect(screen.queryByRole('button',{name:'collections'})).toBeNull();});
test('inactive membership denied',async()=>{setup('owner',false);await screen.findByRole('option',{name:'Alpha'});await act(async()=>{fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:'a'}});});expect(await screen.findByRole('alert')).toHaveTextContent('Financial access denied');});
test('tenant switch clears selected invoice',async()=>{await invoice();await select('b');await screen.findByText('BETA-1');expect(screen.queryByRole('heading',{name:'Selected invoice'})).toBeNull();});
test('pagination sends offset and disables next at end',async()=>{await ready();fireEvent.click(screen.getByRole('button',{name:/^Next$/}));await waitFor(()=>expect(screen.getByRole('button',{name:/^Next$/})).toBeDisabled());expect(api.mock.calls.some(c=>c[0].includes('offset=50'))).toBe(true);});
test('cash payment and change',async()=>{await invoice();fill('Amount','40');fill('Cash received','50');expect(screen.getByText('Change: 10.00')).toBeInTheDocument();fireEvent.click(screen.getByRole('button',{name:'Record payment'}));await screen.findByText(/Transaction recorded/);expect(posts()[0][2]).toMatchObject({method:'cash',amount:'40.00',cash_received:'50.00',reference:null});await screen.findByText('60.00');});
test('rejects insufficient cash',async()=>{await invoice();fill('Amount','40');fill('Cash received','10');fireEvent.click(screen.getByRole('button',{name:'Record payment'}));expect(await screen.findByRole('alert')).toHaveTextContent('insufficient');expect(posts()).toHaveLength(0);});
test.each(['upi','debit_card','credit_card','bank_transfer'])('records %s',async method=>{await invoice();fill('Payment method',method);fill('Amount','20');fill('Reference',' REF-1 ');fireEvent.click(screen.getByRole('button',{name:'Record payment'}));await screen.findByText(/Transaction recorded/);expect(posts()[0][2]).toMatchObject({method,amount:'20.00',reference:'REF-1',cash_received:null});});
test('uncertain retry preserves payload and key',async()=>{await invoice();fail=true;fill('Amount','10');fill('Cash received','10');fireEvent.click(screen.getByRole('button',{name:'Record payment'}));const retry=await screen.findByRole('button',{name:'Retry same transaction'});await waitFor(()=>expect(retry).toBeEnabled());expect(screen.getByLabelText('Restaurant')).toBeDisabled();fireEvent.click(retry);await screen.findByText(/Transaction recorded/);expect(posts()).toHaveLength(2);expect(posts()[0][2]).toEqual(posts()[1][2]);});
test('refund submits reason and reference',async()=>{await transaction();fill('Amount','10');fill('Reference','REFUND-1');fill('Refund reason','Returned');fireEvent.click(screen.getByRole('button',{name:'Record refund'}));await screen.findByText(/Transaction recorded/);expect(posts()[0][2]).toMatchObject({amount:'10.00',reason:'Returned',reference:'REFUND-1'});});
test('cashier cannot submit refunds',async()=>{await transaction('cashier');expect(screen.queryByRole('button',{name:'Record refund'})).toBeNull();});
test('refund over remaining rejected',async()=>{await transaction();fill('Amount','31');fill('Reference','R');fill('Refund reason','Returned');fireEvent.click(screen.getByRole('button',{name:'Record refund'}));expect(await screen.findByRole('alert')).toHaveTextContent('Invalid refundable amount');expect(posts()).toHaveLength(0);});
test('transaction filter and refund empty state',async()=>{await ready();fireEvent.click(screen.getByRole('button',{name:'transactions'}));await screen.findByText('PAY-REF');fill('Exact reference','PAY-REF');await waitFor(()=>expect(api.mock.calls.some(c=>c[0].includes('reference=PAY-REF'))).toBe(true));fireEvent.click(screen.getByRole('button',{name:'refunds'}));await screen.findByText('No records found.');await waitFor(()=>expect(api.mock.calls.some(c=>c[0].includes('/refunds?'))).toBe(true));});
test.each(['owner','cashier'])('reconciliation permissions for %s',async role=>{await ready(role);fireEvent.click(screen.getByRole('button',{name:'reconciliation'}));await screen.findByText('90.00');expect(screen.getByText('Timezone: Asia/Kolkata')).toBeInTheDocument();expect(Boolean(screen.queryByRole('button',{name:'Export transaction CSV'}))).toBe(role==='owner');fill('Report','daily');await waitFor(()=>expect(api.mock.calls.some(c=>c[0].includes('/reconciliation/daily?'))).toBe(true));});
