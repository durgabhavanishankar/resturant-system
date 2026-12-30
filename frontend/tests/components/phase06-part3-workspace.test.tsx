import {render,screen,fireEvent,within,waitFor} from '@testing-library/react';
import {beforeEach,it,expect,vi} from 'vitest';
import Workspace from '@/components/menu/Workspace';
const {api,rows,mutate}=vi.hoisted(()=>({api:vi.fn(),rows:vi.fn(),mutate:vi.fn()}));
vi.mock('@/lib/restaurants',()=>({restaurantApi:api,root:(id:string)=>'/restaurants/'+id}));
vi.mock('@/lib/supabase/client',()=>({createClient:vi.fn()}));
vi.mock('@/lib/menu',async(importOriginal)=>({...await importOriginal<typeof import('@/lib/menu')>(),listRows:rows,menuApi:mutate,imageRequest:vi.fn(async()=>null)}));
const root='/restaurants/r1/menu';
const category={id:'c1',name:'Mains',is_active:true,sort_order:0};
const item={id:'i1',name:'Rice',category_id:'c1',is_active:true,is_available:true,sort_order:0,price:'20.00'};
const access={view:true,edit:true,availability:true};
beforeEach(()=>{api.mockReset();rows.mockReset();mutate.mockReset();rows.mockImplementation(async(p:string)=>p===root+'/categories'?[category]:p===root+'/items'?[item]:[]);mutate.mockResolvedValue({});api.mockImplementation(async(p:string)=>p.endsWith('/membership')?{role:'owner',is_active:true}:{items:[{id:'r1',name:'Cafe',currency:'INR',is_active:true}],has_next:false});});

const section=(name:string)=>within(screen.getByRole('heading',{name}).closest('section')!);

const path=root+'/items/i1';
const variant={...item,id:'v1',name:'Large'};
const group={id:'g1',name:'Extras',is_active:true,min_selections:0,max_selections:2,sort_order:0};
const option={...item,id:'o1',name:'Sauce'};
async function open(){rows.mockImplementation(async(p:string)=>p===root+'/categories'?[category]:p===root+'/items'?[item]:p===path+'/variants'?[variant]:p===path+'/addon-groups'?[group]:p===root+'/addon-groups/g1/addon-options'?[option]:[]);render(<Workspace root={root} access={access} currency="INR"/>);fireEvent.click(await screen.findByText('Manage details'));await section('Variants').findByText('Large',{exact:false});await screen.findByText('Extras',{exact:true});}
it('creates variant',async()=>{await open();fireEvent.click(screen.getByText('Add variant'));fireEvent.change(screen.getByLabelText('Name'),{target:{value:'Small'}});fireEvent.change(screen.getByLabelText('Price'),{target:{value:'10.00'}});fireEvent.click(screen.getByText('Save'));await waitFor(()=>expect(mutate).toHaveBeenCalledWith(path+'/variants','POST',expect.objectContaining({name:'Small',price:'10.00'})));});
it('rejects invalid group bounds then saves valid bounds',async()=>{await open();fireEvent.click(screen.getByText('Add group'));fireEvent.change(screen.getByLabelText('Name'),{target:{value:'Sides'}});fireEvent.change(screen.getByLabelText('Minimum selections'),{target:{value:'3'}});fireEvent.click(screen.getByText('Save'));expect(screen.getByRole('alert')).toHaveTextContent('Minimum exceeds maximum');expect(mutate).not.toHaveBeenCalled();fireEvent.change(screen.getByLabelText('Maximum selections'),{target:{value:'4'}});fireEvent.click(screen.getByText('Save'));await waitFor(()=>expect(mutate).toHaveBeenCalledWith(path+'/addon-groups','POST',expect.objectContaining({min_selections:3,max_selections:4})));});
it('creates addon option',async()=>{await open();fireEvent.click(section('Add-on groups').getByText('Manage details'));await screen.findByRole('heading',{name:'Add-on options'});fireEvent.click(screen.getByText('Add option'));fireEvent.change(screen.getByLabelText('Name'),{target:{value:'Chutney'}});fireEvent.click(screen.getByText('Save'));await waitFor(()=>expect(mutate).toHaveBeenCalledWith(root+'/addon-groups/g1/addon-options','POST',expect.objectContaining({name:'Chutney'})));});
it('calculates customized administrative quotation',async()=>{await open();mutate.mockResolvedValue({base_price:'20',addons_price:'5',unit_price:'25',subtotal:'50'});fireEvent.change(screen.getByLabelText('Variant'),{target:{value:'v1'}});fireEvent.click(await screen.findByRole('checkbox',{name:/Sauce/}));fireEvent.change(screen.getByLabelText('Quantity'),{target:{value:'2'}});fireEvent.click(screen.getByText('Calculate'));expect(await screen.findByText('Total INR 50')).toBeVisible();expect(mutate).toHaveBeenCalledWith(path+'/quote','POST',{variant_id:'v1',option_ids:['o1'],quantity:2});fireEvent.click(screen.getByRole('checkbox',{name:/Sauce/}));expect(screen.queryByText('Total INR 50')).toBeNull();});
it('reports administrative quote failure',async()=>{await open();mutate.mockRejectedValueOnce(new Error('quote rejected'));fireEvent.click(screen.getByText('Calculate'));expect(await screen.findByRole('alert')).toHaveTextContent('quote rejected');});
it('edits variant',async()=>{await open();mutate.mockResolvedValueOnce(variant);fireEvent.click(section('Variants').getByText('Edit'));await screen.findByRole('heading',{name:'Edit variant'});fireEvent.change(screen.getByLabelText('Name'),{target:{value:'Family'}});fireEvent.click(screen.getByText('Save'));await waitFor(()=>expect(mutate).toHaveBeenCalledWith(path+'/variants/v1','PUT',expect.objectContaining({name:'Family'})));});
