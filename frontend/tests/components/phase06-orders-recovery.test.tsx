import {render,screen,fireEvent,waitFor} from '@testing-library/react';
import {beforeEach,it,expect,vi} from 'vitest';
import Orders from '@/app/dashboard/orders/page';
const {request}=vi.hoisted(()=>({request:vi.fn()}));
vi.mock('@/lib/api',()=>({request}));
const order={id:'o1',number:'ORD-1',status:'pending',total:'20.00',items:[{name:'Rice',quantity:1}]};
beforeEach(()=>request.mockReset());
function open(){render(<Orders/>);fireEvent.change(screen.getByLabelText('Restaurant ID'),{target:{value:'r1'}});fireEvent.click(screen.getByRole('button',{name:'Load / refresh orders'}));}
it('loads and transitions order with expected status',async()=>{request.mockResolvedValueOnce({data:[order]}).mockResolvedValueOnce({}).mockResolvedValueOnce({data:[{...order,status:'accepted'}]});open();fireEvent.click(await screen.findByRole('button',{name:'Mark accepted'}));await screen.findByRole('button',{name:'Mark preparing'});expect(request).toHaveBeenCalledWith('/restaurants/r1/orders/o1/status',{method:'PATCH',body:JSON.stringify({expected:'pending',status:'accepted'})},true);});
it('reports load failure and allows retry',async()=>{request.mockRejectedValueOnce(new Error('offline'));open();expect(await screen.findByRole('alert')).toHaveTextContent('offline');await waitFor(()=>expect(screen.getByRole('button',{name:'Load / refresh orders'})).toBeEnabled());request.mockResolvedValueOnce({data:[order]});fireEvent.click(screen.getByRole('button',{name:'Load / refresh orders'}));await screen.findByRole('button',{name:'Mark accepted'});});
it('does not offer transition for served order',async()=>{request.mockResolvedValueOnce({data:[{...order,status:'served'}]});open();await screen.findByText(/ORD-1/);expect(screen.queryByRole('button',{name:/Mark/})).toBeNull();});
