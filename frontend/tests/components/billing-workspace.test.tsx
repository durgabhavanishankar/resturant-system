import {render,screen,fireEvent,waitFor,act} from '@testing-library/react';
import {vi,test,expect} from 'vitest';
import Page from '@/app/dashboard/billing/page';
import Workspace from '@/components/billing/Workspace';
import {billing} from '@/lib/billing';
vi.mock('@/lib/billing',async(importOriginal)=>({...await importOriginal<typeof import('@/lib/billing')>(),billing:vi.fn()}));
const api=vi.mocked(billing);
function setup(role='owner'){
 api.mockImplementation(async(path)=>{
 if(path.startsWith('/restaurants?'))return {items:[{id:'a',name:'Alpha'},{id:'b',name:'Beta'}]};
 if(path.endsWith('/membership'))return {role,is_active:true};
 if(path.includes('/eligible-orders'))return {items:[{id:path.includes('/a/')?'one':'two',order_number:path.includes('/a/')?'ORDER-A':'ORDER-B',table_id:'t',table_label:'Table 1',currency:'INR',subtotal:'110.00'}],has_more:false};
 throw Error('Configure billing first');
 });
 render(<Workspace/>);
}
async function select(name='a'){
 await screen.findByRole('option',{name:'Alpha'});
 fireEvent.change(screen.getByRole('combobox'),{target:{value:name}});
}
test('discount modes are mutually exclusive',async()=>{
 setup();await select();await screen.findByText(/ORDER-A/);
 const fixed=screen.getByLabelText('Fixed discount'),percent=screen.getByLabelText('Discount %');
 fireEvent.change(fixed,{target:{value:'10'}});fireEvent.change(percent,{target:{value:'5'}});expect(fixed).toHaveValue(0);
 fireEvent.change(fixed,{target:{value:'2'}});expect(percent).toHaveValue(0);
});
test('configuration error gives actionable guidance',async()=>{
 setup();await select();fireEvent.click(await screen.findByRole('checkbox'));fireEvent.click(screen.getByText('Request quotation'));
 expect(await screen.findByRole('alert')).toHaveTextContent('Open settings');
});
test('tenant switch clears selection',async()=>{
 setup();await select();fireEvent.click(await screen.findByRole('checkbox'));await select('b');await screen.findByText(/ORDER-B/);expect(screen.queryByText(/ORDER-A/)).not.toBeInTheDocument();expect(screen.getByText('0 selected')).toBeInTheDocument();
});
test('waiter is denied', async () => {
    setup('waiter');

    await screen.findByRole('option', {name: 'Alpha'});

    const restaurant = screen.getByRole('combobox');

    await act(async () => {
        fireEvent.change(restaurant, {
            target: {value: 'a'}
        });
    });

    const alert = await screen.findByRole('alert');

    expect(alert).toHaveTextContent('Billing access denied');

    expect(screen.queryByText('Request quotation'))
        .not.toBeInTheDocument();

    expect(screen.queryByText('Eligible served orders'))
        .not.toBeInTheDocument();

    expect(screen.queryByText('settings'))
        .not.toBeInTheDocument();

    expect(api).toHaveBeenCalledWith(
        '/restaurants/a/membership',
        'GET',
        undefined,
        expect.any(AbortSignal)
    );

    expect(
        api.mock.calls.some(
            ([path]) => path.includes('/eligible-orders')
        )
    ).toBe(false);
});

const snap={currency:'INR',gstin:'GST-TEST',order_ids:['one'],items:[{id:'one',name:'Tea',quantity:2,unit_price:'10.00',subtotal:'20.00',tax_rate:'5',discount:'0'}],totals:{total:'21.00',groups:[{rate:'5',taxable:'20.00',cgst:'0.50',sgst:'0.50',igst:'0',tax:'1.00'}]}};
const draft={id:'bill1',status:'draft',invoice_number:null,created_at:'2026-12-10',total:'21.00',snapshot:snap};
const final={...draft,status:'finalized',invoice_number:'INV-1'};
function workflow(role='owner'){
 api.mockImplementation(async(path,method)=>{
 if(path.startsWith('/restaurants?'))return {items:[{id:'a',name:'Alpha'}]};
 if(path.endsWith('/membership'))return {role,is_active:true};
 if(path.includes('/eligible-orders'))return {items:[{id:'one',order_number:'ORDER-A',table_id:'t',currency:'INR',subtotal:'20.00'}],has_more:true};
 if(path.endsWith('/quote'))return snap;
 if(path.endsWith('/finalize'))return final;
 if(path.endsWith('/cancel'))return {...draft,status:'cancelled'};
 if(path.includes('/events?'))return {items:[{id:'e',action:'created',created_at:'2026-12-10',actor_user_id:'actor'}],has_more:!path.includes('offset=50')};
 if(path.includes('/pdf?'))throw Error('PDF unavailable');
 if(path.endsWith('/bills/bill1'))return draft;
 if(path.includes('/bills?'))return {items:[draft],has_more:true};
 if(path.endsWith('/bills')&&method==='POST')return draft;
 if(path.endsWith('/settings'))return {configured:true,inclusive:false,classification:'intra',tax_rate:'5',item_rates:{},charge_rate:null,round_to_rupee:false};
 throw Error(path);
 });
 render(<Page/>);
}
async function openDraft(){await select();fireEvent.click(await screen.findByRole('checkbox'));fireEvent.click(screen.getByText('Request quotation'));fireEvent.click(await screen.findByText('Create draft bill'));await screen.findByText('Finalize invoice');await waitFor(()=>expect(screen.getByRole('status')).toHaveTextContent('owner'));}
test('creates and finalizes a quoted bill, audits and handles PDF failure',async()=>{
 workflow();await openDraft();const confirm=vi.spyOn(window,'confirm').mockReturnValue(true);
 try{fireEvent.click(screen.getByText('Audit events'));await screen.findByText('Financial audit trail');fireEvent.click(screen.getByText('Next events'));await waitFor(()=>expect(api).toHaveBeenCalledWith(expect.stringContaining('events?offset=50')));await waitFor(()=>expect(screen.getByText('Previous events')).toBeEnabled());fireEvent.click(screen.getByText('Previous events'));await waitFor(()=>expect(screen.getByText('Finalize invoice')).toBeEnabled());fireEvent.click(screen.getByText('Finalize invoice'));await screen.findByText('Download PDF');await waitFor(()=>expect(screen.getByText('Download PDF')).toBeEnabled());fireEvent.change(screen.getByLabelText('Print format'),{target:{value:'58'}});fireEvent.click(screen.getByText('Download PDF'));expect(await screen.findByRole('alert')).toHaveTextContent('PDF unavailable');expect(api).toHaveBeenCalledWith(expect.stringContaining('paper=58'));}finally{confirm.mockRestore()}
});
test('cancels draft after confirmation',async()=>{workflow();await openDraft();const confirm=vi.spyOn(window,'confirm').mockReturnValue(true);try{fireEvent.click(screen.getByText('Cancel draft'));await screen.findByText('Bill bill1 · cancelled');expect(screen.queryByText('Download PDF')).not.toBeInTheDocument()}finally{confirm.mockRestore()}});
test('edits and saves financial settings',async()=>{workflow();await select();await screen.findByText(/ORDER-A/);fireEvent.click(screen.getByText('settings'));await screen.findByText('Save settings');fireEvent.click(screen.getByLabelText('Inclusive tax'));fireEvent.change(screen.getByLabelText('Classification'),{target:{value:'inter'}});fireEvent.change(screen.getByLabelText(/Item rate overrides/),{target:{value:'{"item":"12"}'}});fireEvent.change(screen.getByLabelText('Charge rate'),{target:{value:'5'}});fireEvent.click(screen.getByLabelText('Round to rupee'));fireEvent.click(screen.getByText('Save settings'));await waitFor(()=>expect(api).toHaveBeenCalledWith('/restaurants/a/billing/settings','PUT',{inclusive:true,classification:'inter',item_rates:{item:'12'},charge_rate:'5',round_to_rupee:true}));await waitFor(()=>expect(screen.getByText('Save settings')).toBeEnabled())});
test('filters history and navigates pages',async()=>{workflow();await select();await screen.findByText(/ORDER-A/);fireEvent.click(screen.getByText('history'));await screen.findByText(/bill1 · draft/);for(const [label,value] of [['Bill status','draft'],['Exact invoice number','INV-1'],['From (local date)','2026-12-01'],['Through (local date)','2026-12-10']]){fireEvent.change(screen.getByLabelText(label),{target:{value}});await waitFor(()=>expect(screen.getByRole('status')).toHaveTextContent('owner'));}await waitFor(()=>expect(api).toHaveBeenCalledWith(expect.stringContaining('created_before='),'GET',undefined,expect.any(AbortSignal)));fireEvent.click(screen.getByText('Next'));await waitFor(()=>expect(screen.getByText('Previous')).toBeEnabled());fireEvent.click(screen.getByText('Previous'));fireEvent.click(await screen.findByText(/bill1 · draft/));await screen.findByText('Finalize invoice')});
test('cashier quotation excludes adjustments',async()=>{workflow('cashier');await select();fireEvent.click(await screen.findByRole('checkbox'));expect(screen.queryByLabelText('Fixed discount')).not.toBeInTheDocument();fireEvent.click(screen.getByText('Request quotation'));await screen.findByText('Create draft bill');expect(api).toHaveBeenCalledWith('/restaurants/a/billing/quote','POST',{order_ids:['one'],discount:'0',discount_percent:'0',charge:'0'})});
