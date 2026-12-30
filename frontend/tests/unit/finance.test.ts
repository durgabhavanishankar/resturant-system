import {describe,it,expect} from 'vitest';
import {cents,decimal,paymentBody,refundBody,query,methods} from '@/lib/finance';
describe('financial input contracts',()=>{
 it.each(['','-1','1.001','1e2','NaN','1000000000000'])('rejects %s',v=>expect(()=>cents(v)).toThrow());
 it('preserves exact cents',()=>expect(decimal(cents('999999999999.99'))).toBe('999999999999.99'));
 it('validates cash',()=>{expect(paymentBody('cash','10','20','','30','key')).toEqual({method:'cash',amount:'10.00',cash_received:'20.00',reference:null,idempotency_key:'key'});expect(()=>paymentBody('cash','10','9','','30','key')).toThrow();});
 it.each(methods.filter(m=>m!=='cash'))('validates %s',m=>{expect(paymentBody(m,'1','',' ref ','2','key').reference).toBe('ref');expect(()=>paymentBody(m,'1','','','2','key')).toThrow()});
 it('rejects overpayment and zero',()=>{expect(()=>paymentBody('cash','3','3','','2','k')).toThrow();expect(()=>paymentBody('cash','0','0','','2','k')).toThrow()});
 it('validates refunds',()=>{expect(refundBody('2','2','cash',' reason ','','k').reference).toBeNull();expect(refundBody('1','2','upi','reason','ref','k').reference).toBe('ref');expect(()=>refundBody('3','2','cash','reason','','k')).toThrow();expect(()=>refundBody('1','2','cash','','','k')).toThrow();expect(()=>refundBody('1','2','upi','reason','','k')).toThrow()});
 it('encodes filters',()=>expect(query({offset:0,invoice:'A&B',method:''})).toBe('offset=0&invoice=A%26B'));
});
