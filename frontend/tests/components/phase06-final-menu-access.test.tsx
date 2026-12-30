import {render,screen,fireEvent,waitFor} from '@testing-library/react';
import {it,expect,vi} from 'vitest';
import MenuPage from '@/app/dashboard/menu/page';
const {api}=vi.hoisted(()=>({api:vi.fn()}));
vi.mock('@/lib/restaurants', async (importOriginal) => {
    const actual = await importOriginal<typeof import('@/lib/restaurants')>();
    return { ...actual, restaurantApi: api };
});
vi.mock('@/components/menu/Workspace',()=>({default:()=> <div>Menu workspace ready</div>}));
const first={id:'r1',name:'Cafe',currency:'INR',is_active:true};
const second={id:'r2',name:'Bistro',currency:'INR',is_active:true};
it('navigates restaurant pages and clears the previous restaurant selection',async()=>{
 api.mockReset();api.mockImplementation(async(p:string)=>p.endsWith('/membership')?{role:'owner',is_active:true}:p.includes('page=2&')?{items:[second],has_next:false}:{items:[first],has_next:true});
 render(<MenuPage/>);await screen.findByRole('option',{name:'Cafe'});
 fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:'r1'}});await screen.findByText('Menu workspace ready');
 fireEvent.click(screen.getByRole('button',{name:'Next restaurants'}));await screen.findByRole('option',{name:'Bistro'});
 expect(screen.getByLabelText('Restaurant')).toHaveValue('');expect(screen.queryByText('Menu workspace ready')).not.toBeInTheDocument();expect(screen.getByRole('button',{name:'Next restaurants'})).toBeDisabled();
 fireEvent.click(screen.getByRole('button',{name:'Previous restaurants'}));await screen.findByRole('option',{name:'Cafe'});expect(screen.getByRole('button',{name:'Previous restaurants'})).toBeDisabled();expect(api).toHaveBeenCalledWith('/restaurants?status=all&page=2&limit=100');
});
it('reports membership lookup failure without opening the workspace',async()=>{
 api.mockReset();api.mockImplementation(async(p:string)=>{if(p.endsWith('/membership'))throw new Error('Membership unavailable');return {items:[first],has_next:false};});
 render(<MenuPage/>);await screen.findByRole('option',{name:'Cafe'});fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:'r1'}});await waitFor(()=>expect(screen.getByRole('alert')).toHaveTextContent('Membership unavailable'));expect(screen.queryByText('Menu workspace ready')).not.toBeInTheDocument();
});
