import { beforeEach, describe, it, expect, vi } from 'vitest';
import {
  render,
  screen,
  fireEvent,
  waitFor,
} from '@testing-library/react';

import TablesPage from '@/app/dashboard/tables/page';
import OrderEntry from '@/app/order/[token]/page';

const { request, qr } = vi.hoisted(() => ({
  request: vi.fn(),
  qr: vi.fn(),
}));

vi.mock('@/lib/api', () => ({ request }));

vi.mock('qrcode', () => ({
  default: {
    toDataURL: qr,
  },
}));

vi.mock('next/navigation', () => ({
  useParams: () => ({
    token: 'A'.repeat(43),
  }),
}));

const root = '/restaurants/r1/tables';
const token = 'A'.repeat(43);

const table = {
  id: 't1',
  restaurant_id: 'r1',
  table_number: 1,
  table_name: 'Test table',
  capacity: 4,
  section: 'Indoor',
  is_active: true,
  qr_version: 1,
};

const page = (items: unknown[]) => ({
  items,
  page: 1,
  total: items.length,
  has_next: false,
  has_previous: false,
});

const ok = (data: unknown) => ({
  status: 'success',
  data,
});

let role: string;
let fail: boolean;

beforeEach(() => {
  role = 'owner';
  fail = false;

  request.mockReset();
  qr.mockReset();

  qr.mockResolvedValue('data:image/png;base64,AAAA');

  request.mockImplementation(
    async (path: string, options: { method: string }) => {
      if (path.startsWith('/restaurants?')) {
        return ok(
          page([
            {
              id: 'r1',
              name: 'Test restaurant',
              is_active: true,
            },
          ]),
        );
      }

      if (path.endsWith('/membership')) {
        return ok({
          role,
          is_active: true,
        });
      }

      if (path.endsWith('/summary')) {
        return ok({
          total_tables: 1,
          active_tables: 1,
          inactive_tables: 0,
        });
      }

      if (path.startsWith(root + '?')) {
        if (fail) {
          throw new Error('Service unavailable');
        }

        return ok(page([table]));
      }

      if (
        path.endsWith('/qr') ||
        path.endsWith('/rotate')
      ) {
        return ok({
          table_id: 't1',
          qr_token: token,
          customer_path: '/order/' + token,
          qr_version: 1,
        });
      }

      if (path.includes('/menu/items?')) {
        return ok({
          items: [],
          total: 0,
        });
      }

      if (path === '/public/tables/' + token + '/menu') {
        if (fail) {
          throw new Error('Unavailable');
        }

        return ok({
          restaurant_name: 'Test restaurant',
          table_number: 1,
          table_name: 'Test table',
          currency: 'INR',
          categories: [],
        });
      }

      if (
        options.method === 'POST' ||
        options.method === 'PATCH'
      ) {
        return ok(table);
      }

      throw new Error('Unexpected request ' + path);
    },
  );
});

const click = (name: string) =>
  fireEvent.click(
    screen.getByRole('button', { name }),
  );

async function open() {
  render(<TablesPage />);

  await screen.findByRole('option', {
    name: 'Test restaurant',
  });

  fireEvent.change(
    screen.getByLabelText('Restaurant'),
    {
      target: {
        value: 'r1',
      },
    },
  );
}

async function ready() {
  await open();

  await screen.findByRole('heading', {
    name: 'Test table',
  });
}

function change(label: string, value: string) {
  fireEvent.change(
    screen.getByLabelText(label),
    {
      target: { value },
    },
  );
}

describe('table dashboard', () => {
  it('creates a table and reloads', async () => {
    await ready();

    click('+ Add table');

    change('Table number', '2');
    change('Table name', 'New table');

    click('Save');

    await screen.findByText('Table saved.');

    expect(request).toHaveBeenCalledWith(
      root,
      {
        method: 'POST',
        body: JSON.stringify({
          table_number: 2,
          capacity: 4,
          table_name: 'New table',
          section: null,
        }),
      },
      true,
    );

    await screen.findByRole('heading', {
      name: 'Test table',
    });
  });

  it('creates a bulk request', async () => {
    await ready();

    click('Bulk create');

    change('Starting table number', '10');
    change('Quantity', '2');

    click('Save');

    await screen.findByText('Table saved.');

    expect(request).toHaveBeenCalledWith(
      root + '/bulk',
      {
        method: 'POST',
        body: JSON.stringify({
          tables: [10, 11].map((n) => ({
            table_number: n,
            capacity: 4,
            table_name: `Table ${n}`,
            section: null,
          })),
        }),
      },
      true,
    );
  });

  it('edits capacity', async () => {
    await ready();

    click('Edit');

    change('Capacity', '6');

    click('Save');

    await screen.findByText('Table saved.');

    expect(request).toHaveBeenCalledWith(
      root + '/t1',
      {
        method: 'PATCH',
        body: JSON.stringify({
          table_number: 1,
          capacity: 6,
          table_name: 'Test table',
          section: 'Indoor',
        }),
      },
      true,
    );
  });

  it('renders QR and download link', async () => {
    await ready();

    click('View QR');

    await screen.findByAltText(
      'Scannable table QR code',
    );

    expect(qr).toHaveBeenCalledWith(
      expect.stringContaining('/order/' + token),
      {
        width: 640,
        margin: 4,
        errorCorrectionLevel: 'M',
      },
    );

    expect(
      screen.getByRole('link', {
        name: 'Download PNG',
      }),
    ).toHaveAttribute(
      'download',
      'table-1-v1.png',
    );
  });

  it('restricts waiter actions', async () => {
    role = 'waiter';

    await ready();

    expect(
      screen.queryByRole('button', {
        name: '+ Add table',
      }),
    ).not.toBeInTheDocument();

    expect(
      screen.queryByRole('button', {
        name: 'View QR',
      }),
    ).not.toBeInTheDocument();
  });

  it('recovers after a failed list request', async () => {
    fail = true;

    await open();

    await screen.findByText(
      'Service unavailable',
    );

    fail = false;

    click('Refresh');

    await screen.findByRole('heading', {
      name: 'Test table',
    });
  });

  it('filters by search', async () => {
    await ready();

    change('Search', 'Indoor');

    await waitFor(() =>
      expect(request).toHaveBeenCalledWith(
        root +
          '?page=1&limit=20&status=all&search=Indoor',
        {
          method: 'GET',
        },
        true,
      ),
    );
  });
});

describe('public entry', () => {
  it('resolves without authentication', async () => {
    render(<OrderEntry />);

    await screen.findByText(/Table verified/);

    // Verify the public menu endpoint without staff authentication.
    expect(request).toHaveBeenCalledWith(
      '/public/tables/' + token + '/menu',
      {
        method: 'GET',
      },
      false,
    );
  });

  it('displays unavailable state', async () => {
    fail = true;

    render(<OrderEntry />);

    expect(
      await screen.findByRole('alert'),
    ).toHaveTextContent(
      'This table is unavailable',
    );
  });
});
