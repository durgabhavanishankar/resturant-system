import {render,screen,fireEvent,waitFor,cleanup,within,act} from '@testing-library/react';
import {beforeEach,afterEach,it,expect,vi} from 'vitest';
import Stations from '@/app/dashboard/kitchen/stations/page';
import Routing from '@/app/dashboard/kitchen/routing/page';
import Settings from '@/app/dashboard/kitchen/settings/page';
import Operations from '@/app/dashboard/kitchen/operations/page';
import Waiter from '@/app/dashboard/waiter/page';
const {request}=vi.hoisted(()=>({request:vi.fn()}));
vi.mock('@/lib/api',()=>({request}));
let role:string, offline:boolean, fail:boolean, empty:boolean;
const stations=[{id:'s1',name:'Main',is_active:true},{id:'s2',name:'Drinks',is_active:true},{id:'s3',name:'Old',is_active:false}];
beforeEach(()=>{role='owner';offline=false;fail=false;empty=false;request.mockReset();request.mockImplementation(async(path:string,options?:{method?:string})=>{
 if(options?.method){if(fail)throw new Error('Mutation failed');return {data:{}};}
 if(path.startsWith('/restaurants?'))return {data:{items:[{id:'r1',name:'Branch'},{id:'r2',name:'Other'}]}};
 if(offline)throw new Error('Offline');
 if(path.endsWith('/membership'))return {data:{role,is_active:true}};
 if(path.includes('/stations?'))return {data:{items:stations}};
 if(path.includes('/assignments?'))return {data:{items:[{id:'a1',station_id:'s1',menu_item_id:'i1',category_id:null}]}};
 if(path.includes('/menu/items?'))return {data:{items:[{id:'i1',name:'Rice'}]}};
 if(path.includes('/menu/categories?'))return {data:{items:[{id:'c1',name:'Food'}]}};
 if(path.endsWith('/settings'))return {data:{default_station_id:'s1',target_minutes:20}};
 if(path.endsWith('/workload'))return {data:[{station_id:'s1',status:'pending',count:3}]};
 if(path.endsWith('/analytics'))return {data:{target_minutes:20,stations:[]}};
 if(path.includes('/audit?'))return {data:{items:[],has_next:false}};
 if(path.includes('/service-queue?'))return {data:{items:empty?[]:[{id:'o1',number:'ORD-1',table_number:7,table_name:null,status:'ready',items:[{name:'Rice',quantity:2,variant:'Large',instructions:'No salt'}]}],has_next:true}};
 throw new Error(path);
});});
afterEach(()=>{cleanup();vi.useRealTimers();});
async function open(Page:typeof Stations){render(<Page/>);await screen.findByRole('option',{name:'Branch'});fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:'r1'}});await screen.findByText('Connected');}
async function sent(path:string,method:string,body?:object){await waitFor(()=>expect(request).toHaveBeenCalledWith(path,{method,...(body?{body:JSON.stringify(body)}:{})},true));await waitFor(()=>expect(screen.getByLabelText('Restaurant')).not.toBeDisabled());}
const base='/restaurants/r1/kitchen';
it('creates station with trimmed name',async()=>{await open(Stations);fireEvent.change(screen.getByLabelText('Station name'),{target:{value:' New '}});fireEvent.click(screen.getByRole('button',{name:'Create station'}));await sent(base+'/stations','POST',{name:'New'});});
it('renames station',async()=>{await open(Stations);const input=screen.getByLabelText('Rename Main');fireEvent.change(input,{target:{value:'Hot'}});fireEvent.submit(input.closest('form')!);await sent(base+'/stations/s1','PATCH',{name:'Hot'});});
it('activates and deactivates',async()=>{await open(Stations);fireEvent.click(screen.getByRole('button',{name:'Activate'}));await sent(base+'/stations/s3/activate','POST');fireEvent.click(within(screen.getByText('Main — Active').closest('article')!).getByRole('button',{name:'Deactivate'}));await sent(base+'/stations/s1/deactivate','POST');});
it('shows mutation failure',async()=>{await open(Stations);fail=true;fireEvent.click(screen.getByRole('button',{name:'Activate'}));expect(await screen.findByRole('alert')).toHaveTextContent('Mutation failed');});
it.each(['item','category'])('assigns %s',async(kind)=>{await open(Routing);fireEvent.change(screen.getByLabelText('Routing type'),{target:{value:kind}});fireEvent.change(screen.getByLabelText('Routing target'),{target:{value:kind==='item'?'i1':'c1'}});fireEvent.change(screen.getByLabelText('Routing station'),{target:{value:'s2'}});fireEvent.click(screen.getByRole('button',{name:'Assign'}));await sent(base+'/assignments','POST',{station_id:'s2',menu_item_id:kind==='item'?'i1':null,category_id:kind==='category'?'c1':null});});
it('reassigns and removes',async()=>{await open(Routing);fireEvent.change(screen.getByLabelText('Reassign station'),{target:{value:'s2'}});fireEvent.click(screen.getByRole('button',{name:'Reassign'}));await sent(base+'/assignments/a1','PATCH',{station_id:'s2'});fireEvent.click(screen.getByRole('button',{name:'Remove assignment'}));await sent(base+'/assignments/a1','DELETE');});
it('updates settings and clears default',async()=>{await open(Settings);fireEvent.change(screen.getByLabelText('Default station'),{target:{value:''}});fireEvent.change(screen.getByLabelText('Target minutes'),{target:{value:'35'}});fireEvent.click(screen.getByRole('button',{name:'Save settings'}));await sent(base+'/settings','PATCH',{default_station_id:null,target_minutes:35});});
it('renders workload and analytics for kitchen',async()=>{role='kitchen';await open(Operations);expect(screen.getByText('pending: 3')).toBeInTheDocument();expect(await screen.findByText(/Current target: 20/)).toBeInTheDocument();expect(screen.queryByText('Ticket audit history')).toBeNull();});
it('serves order and switches history and pages',async()=>{role='waiter';await open(Waiter);expect(screen.getByText(/Order ORD-1/)).toHaveTextContent('Table 7');fireEvent.click(screen.getByRole('button',{name:'Confirm served'}));await sent('/restaurants/r1/orders/o1/status','PATCH',{expected:'ready',status:'served'});fireEvent.click(screen.getByRole('button',{name:'Served history'}));await screen.findByText('Connected');expect(screen.queryByRole('button',{name:'Confirm served'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Next'}));await screen.findByText('Connected');expect(request).toHaveBeenCalledWith('/restaurants/r1/service-queue?status=served&offset=50',expect.anything(),true);fireEvent.click(screen.getByRole('button',{name:'Previous'}));await screen.findByText('Connected');fireEvent.click(screen.getByRole('button',{name:'Ready queue'}));await screen.findByText('Connected');});
it('shows empty queue',async()=>{empty=true;await open(Waiter);expect(screen.getByText('No orders.')).toBeInTheDocument();});
it('denies cashier',async()=>{role='cashier';render(<Stations/>);await screen.findByRole('option',{name:'Branch'});fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:'r1'}});expect(await screen.findByRole('alert')).toHaveTextContent('Access denied');expect(screen.queryByRole('button',{name:'Create station'})).toBeNull();});
it('clears form on tenant switch and refreshes',async()=>{await open(Stations);fireEvent.change(screen.getByLabelText('Station name'),{target:{value:'Private'}});fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:'r2'}});await screen.findByText('Connected');expect(screen.getByLabelText('Station name')).toHaveValue('');fireEvent.click(screen.getByRole('button',{name:'Refresh'}));await waitFor(()=>expect(request).toHaveBeenCalledWith('/restaurants/r2/membership',expect.anything(),true));});
it('polls waiter and recovers',async()=>{vi.useFakeTimers();render(<Waiter/>);await act(async()=>{});fireEvent.change(screen.getByLabelText('Restaurant'),{target:{value:'r1'}});await act(async()=>{});expect(screen.getByText(/Order ORD-1/)).toBeInTheDocument();offline=true;await act(async()=>{await vi.advanceTimersByTimeAsync(5000)});expect(screen.getByRole('alert')).toHaveTextContent('Offline');offline=false;await act(async()=>{await vi.advanceTimersByTimeAsync(5000)});expect(screen.getByText(/Order ORD-1/)).toBeInTheDocument();});

it('ignores delayed previous restaurant response',async()=>{
    const original=request.getMockImplementation()!;
    let release!:()=>void;
    const delayed=new Promise<void>(resolve=>{release=resolve;});

    request.mockImplementation(async(...args)=>{
        const path=String(args[0]);

        if(path.includes('/restaurants/r1/kitchen/stations?')){
            await delayed;
            return {data:{items:[
                {id:'private',name:'Private Station',is_active:true}
            ]}};
        }

        if(path.includes('/restaurants/r2/kitchen/stations?')){
            return {data:{items:[
                {id:'other',name:'Other Station',is_active:true}
            ]}};
        }

        return original(...args);
    });

    render(<Stations/>);
    await screen.findByRole('option',{name:'Branch'});

    fireEvent.change(screen.getByLabelText('Restaurant'),{
        target:{value:'r1'}
    });

    await waitFor(()=>expect(request).toHaveBeenCalledWith(
        expect.stringContaining('/restaurants/r1/kitchen/stations?'),
        expect.anything(),
        true
    ));

    fireEvent.change(screen.getByLabelText('Restaurant'),{
        target:{value:'r2'}
    });

    await screen.findByText('Other Station — Active');

    await act(async()=>{release();});

    expect(screen.getByLabelText('Restaurant')).toHaveValue('r2');
    expect(screen.getByText('Other Station — Active')).toBeInTheDocument();
    expect(screen.queryByText('Private Station — Active')).toBeNull();
});

it('prevents duplicate station creation while mutation is pending',async()=>{
    await open(Stations);

    const original=request.getMockImplementation()!;
    let release!:()=>void;
    const delayed=new Promise<void>(resolve=>{release=resolve;});

    request.mockImplementation(async(...args)=>{
        const path=String(args[0]);
        const options=args[1] as {method?:string}|undefined;

        if(path===base+'/stations'&&options?.method==='POST'){
            await delayed;
            return {data:{}};
        }

        return original(...args);
    });

    const input=screen.getByLabelText('Station name');
    fireEvent.change(input,{target:{value:'Single Station'}});

    const form=input.closest('form')!;

    fireEvent.submit(form);
    fireEvent.submit(form);

    expect(screen.getByRole('button',{
        name:'Create station'
    })).toBeDisabled();

    const submissions=()=>request.mock.calls.filter(
        ([path,options])=>path===base+'/stations'&&
        options?.method==='POST'
    );

    expect(submissions()).toHaveLength(1);

    await act(async()=>{release();});

    await waitFor(()=>expect(screen.getByRole('button',{
        name:'Create station'
    })).not.toBeDisabled());

    expect(submissions()).toHaveLength(1);
});
