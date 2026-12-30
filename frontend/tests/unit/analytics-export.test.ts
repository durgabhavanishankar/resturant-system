import {it,expect} from 'vitest';
import {columns,workbook,pdf} from '@/lib/analytics-export';
it('preserves column order',()=>expect(columns([{a:'1'},{b:'2'}])).toEqual(['a','b']));
it('generates native workbook',async()=>{const b=await workbook([{amount:'100.01'}],'Sales');expect(new Uint8Array(b as ArrayBuffer).slice(0,2)).toEqual(new Uint8Array([80,75]));});
it('generates native PDF',()=>expect(pdf([{amount:'100.01'}],'Sales').output().startsWith('%PDF-')).toBe(true));
