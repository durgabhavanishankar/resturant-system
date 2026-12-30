'use client';
import {useParams} from 'next/navigation';
import OrderingMenu from '@/components/ordering/OrderingMenu';
export default function OrderEntry(){
  const {token}=useParams<{token:string}>();
  return <OrderingMenu key={token} token={token}/>;
}