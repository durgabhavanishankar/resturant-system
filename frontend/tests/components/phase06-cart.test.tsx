import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import CartPanel from '@/components/ordering/Cart';
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock('@/lib/api', () => ({ request }));
const token = 'a'.repeat(43);
const selection = { menu_item_id: 'item1', variant_id: null, option_ids: [], quantity: 1 };
const empty = { id: 'cart1', version: 1, subtotal: '0.00', currency: 'INR', items: [] };
const filled = { ...empty, version: 2, subtotal: '20.00', items: [{ id: 'line1', menu_item_id: 'item1', quantity: 1, subtotal: '20.00' }] };
beforeEach(() => request.mockReset());
afterEach(() => cleanup());
async function start() {
  request.mockResolvedValueOnce({ data: { session_token: 'customer-secret', cart: empty } });
  render(<CartPanel token={token} selection={selection}/>);
  fireEvent.click(screen.getByRole('button', { name: 'Start ordering' }));
  await screen.findByText('INR 0.00');
}
async function add() {
  request.mockResolvedValueOnce({ data: filled });
  fireEvent.change(screen.getByLabelText('Instructions'), { target: { value: 'Less spicy' } });
  fireEvent.click(screen.getByRole('button', { name: 'Add selected item to cart' }));
  await screen.findByText('INR 20.00');
}
it('starts a session and sends versioned selection with customer bearer', async () => {
  await start(); await add();
  expect(request).toHaveBeenLastCalledWith('/public/cart/items', expect.objectContaining({ headers: { Authorization: 'Bearer customer-secret' }, body: JSON.stringify({ ...selection, version: 1, special_instructions: 'Less spicy' }) }));
});
it('disables empty checkout and reports API failures', async () => {
  await start();
  expect((screen.getByRole('button', { name: 'Place order' }) as HTMLButtonElement).disabled).toBe(true);
  request.mockRejectedValueOnce(new Error('Cart version conflict'));
  fireEvent.click(screen.getByRole('button', { name: 'Add selected item to cart' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Cart version conflict');
});
it('reuses checkout key after ambiguous network failure', async () => {
  await start(); await add();
  request.mockRejectedValueOnce(new Error('Network failed'));
  fireEvent.click(screen.getByRole('button', { name: 'Place order' }));
  await screen.findByRole('button', { name: 'Retry order' });
  const first = request.mock.calls.at(-1)?.[1].body;
  request.mockResolvedValueOnce({ data: { id: 'order1', number: 'ORD-1', status: 'pending', total: '20.00' } });
  fireEvent.click(screen.getByRole('button', { name: 'Retry order' }));
  await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('ORD-1'));
  expect(request.mock.calls.at(-1)?.[1].body).toBe(first);
});

it('updates quantity and removes using current cart version', async()=>{await start();await add();request.mockResolvedValueOnce({data:{...filled,version:3,items:[{...filled.items[0],quantity:2}]}});fireEvent.click(screen.getByRole('button',{name:'+'}));await waitFor(()=>expect(request).toHaveBeenLastCalledWith('/public/cart/items/line1',expect.objectContaining({method:'PATCH',body:JSON.stringify({version:2,quantity:2})})));await waitFor(()=>expect(screen.getByRole('button',{name:'Remove'})).toBeEnabled());request.mockResolvedValueOnce({data:{...empty,version:4}});fireEvent.click(screen.getByRole('button',{name:'Remove'}));await screen.findByText('INR 0.00');expect(request).toHaveBeenLastCalledWith('/public/cart/items/line1/remove',expect.objectContaining({method:'POST',body:JSON.stringify({version:3})}));});
