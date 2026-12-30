import {expect,it} from 'vitest';
import {nextStatus,canPrepare,canManage,elapsed,root} from '@/lib/kitchen-display';
it('enforces display transitions',()=>{expect(nextStatus('pending')).toBe('preparing');expect(nextStatus('preparing')).toBe('ready');expect(nextStatus('ready')).toBeNull();expect(nextStatus('cancelled')).toBeNull();});
it('distinguishes preparation and management roles',()=>{expect(canPrepare('kitchen')).toBe(true);expect(canPrepare('waiter')).toBe(false);expect(canManage('kitchen')).toBe(false);expect(canManage('owner')).toBe(true);});
it('calculates elapsed seconds and encodes restaurant scope',()=>{expect(elapsed('2026-01-01T00:00:00Z',Date.parse('2026-01-01T00:01:00Z'))).toBe(60);expect(root('a/b')).toBe('/restaurants/a%2Fb/kitchen');});
