import {render,screen,fireEvent} from '@testing-library/react';
import {it,expect,vi} from 'vitest';
import Menu from '@/components/public-menu/Menu';
const {tableApi}=vi.hoisted(()=>({tableApi:vi.fn()}));
vi.mock('@/lib/tables',()=>({tableApi}));
it('loads a public menu and obtains a server quotation',async()=>{
 tableApi.mockImplementation(async(path:string)=>path.endsWith('/quote')?{subtotal:'12.30'}:path.endsWith('/items/i1')?{id:'i1',name:'Dish',price:'12.30',variants:[],groups:[],images:[]}:path.includes('/items?')?{items:[{id:'i1',name:'Dish',price:'12.30',dietary_type:'vegetarian'}],total:1}:{restaurant_name:'Cafe',table_number:1,currency:'INR',categories:[]});
 render(<Menu token={'a'.repeat(43)}/>);
 fireEvent.click(await screen.findByRole('button',{name:'Customize Dish'},{timeout:5000}));
 fireEvent.click(await screen.findByRole('button',{name:'Calculate price'},{timeout:5000}));
 expect(await screen.findByText('Subtotal before tax: INR 12.30',{}, {timeout:5000})).toBeInTheDocument();
 expect(tableApi).toHaveBeenCalledWith(expect.stringContaining('/quote'),'POST',{variant_id:null,option_ids:[],quantity:1},false);
});


