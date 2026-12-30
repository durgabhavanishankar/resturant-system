'use client';
import {useEffect,useState} from 'react';
import {request} from '@/lib/api';
type Line={id:string;menu_item_id:string;quantity:number;subtotal:string};
type Cart={id:string;version:number;subtotal:string;currency:string;items:Line[]};
type Order={id:string;number:string;status:string;total:string};
export default function CartPanel({token,selection}:{token:string;selection?:{menu_item_id:string;variant_id:string|null;option_ids:string[];quantity:number}}){
 const [session,setSession]=useState(''),[cart,setCart]=useState<Cart|null>(null),[order,setOrder]=useState<Order|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[key,setKey]=useState(''),[instructions,setInstructions]=useState('');
 async function call<T>(path:string,method='GET',body?:unknown,credential=session){return (await request<{data:T}>('/public'+path,{method,headers:credential?{Authorization:`Bearer ${credential}`}:{},...(body===undefined?{}:{body:JSON.stringify(body)})})).data}
 async function run(fn:()=>Promise<void>){setBusy(true);setError('');try{await fn()}catch(e){setError(e instanceof Error?e.message:'Request failed')}finally{setBusy(false)}}
 const orderId=order?.id;
 useEffect(()=>{
  if(!orderId||!session)return;
  let active=true;
  let timer:ReturnType<typeof setTimeout>;
  const controller=new AbortController();
  async function poll(){
   try{
    const result=await request<{data:Order}>('/public/orders/'+orderId,{headers:{Authorization:`Bearer ${session}`},signal:AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])});
    if(active)setOrder(result.data);
   }catch{if(active)setError('Tracking unavailable; retry shortly')}
   finally{if(active)timer=setTimeout(poll,5000)}
  }
  timer=setTimeout(poll,5000);
  return()=>{active=false;clearTimeout(timer);controller.abort()};
 },[orderId,session]);
 return <section className="rounded border p-4 space-y-3" aria-label="Customer cart"><h2 className="font-bold">Your order</h2>{error&&<p role="alert">{error}</p>}{!session?<button disabled={busy} onClick={()=>run(async()=>{const x=await call<{session_token:string;cart:Cart}>('/tables/'+encodeURIComponent(token)+'/customer-sessions','POST');setSession(x.session_token);setCart(x.cart)})}>Start ordering</button>:<>{selection&&cart&&<><label>Instructions<input className="border" maxLength={500} value={instructions} onChange={e=>setInstructions(e.target.value)}/></label><button disabled={busy||!!key} onClick={()=>run(async()=>setCart(await call<Cart>('/cart/items','POST',{...selection,version:cart.version,special_instructions:instructions})))}>Add selected item to cart</button></>}{cart&&<><p>{cart.currency} {cart.subtotal}</p>{cart.items.map(x=><div key={x.id}>{x.menu_item_id} · {x.quantity} · {x.subtotal} <button disabled={busy||!!key} onClick={()=>run(async()=>setCart(await call<Cart>('/cart/items/'+x.id,'PATCH',{version:cart.version,quantity:x.quantity+1})))}>+</button> <button disabled={busy||!!key} onClick={()=>run(async()=>setCart(await call<Cart>('/cart/items/'+x.id+'/remove','POST',{version:cart.version})))}>Remove</button></div>)}<button disabled={busy||!!key} onClick={()=>run(async()=>setCart(await call<Cart>('/cart')))}>Refresh cart</button> <button disabled={busy||!cart.items.length} onClick={()=>run(async()=>{const k=key||crypto.randomUUID();setKey(k);const o=await call<Order>('/orders','POST',{version:cart.version,idempotency_key:k});setOrder(o);setCart(null);setKey('')})}>{key?'Retry order':'Place order'}</button>{key&&<button disabled={busy} onClick={()=>{setKey('');setError('Refresh cart before trying again')}}>Reset retry</button>}</>}{order&&<p role="status">Order {order.number}: {order.status} · {order.total}</p>}{!cart&&<button disabled={busy} onClick={()=>run(async()=>setCart(await call<Cart>('/cart','POST')))}>New cart</button>}</>}</section>
}
