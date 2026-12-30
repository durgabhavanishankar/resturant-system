
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from '@testing-library/react';

import {
  beforeEach,
  it,
  expect,
  vi,
} from 'vitest';

import Restaurants from '@/app/dashboard/restaurants/page';
import Staff from '@/app/dashboard/staff/page';
import { emptyProfile, emptyWeek } from '@/lib/restaurants';

// ---------------------------------------------------------
// API mocking
// ---------------------------------------------------------

const { request } = vi.hoisted(() => ({
  request: vi.fn(),
}));

vi.mock('@/lib/api', () => ({
  request,
}));

// ---------------------------------------------------------
// Test fixtures
// ---------------------------------------------------------

const r = {
  ...emptyProfile,
  id: 'r1',
  name: 'Test branch',
  slug: 'test',
  is_active: true,
  created_at: '2026-01-01',
  updated_at: '2026-01-01',
};

const actor = {
  id: 'a',
  user_id: 'u1',
  role: 'owner',
  is_active: true,
  restaurant_id: 'r1',
  full_name: 'Owner',
};

const member = {
  ...actor,
  id: 'm',
  user_id: 'u2',
  role: 'waiter',
  full_name: 'Test worker',
};

const invitation = {
  id: 'i',
  email: 'invite@example.com',
  role: 'waiter',
  status: 'pending',
  expires_at: '2027-01-01',
};

// ---------------------------------------------------------
// Response helpers
// ---------------------------------------------------------

const page = (items: unknown[]) => ({
  items,
  page: 1,
  total: items.length,
  total_pages: 1,
  has_next: false,
  has_previous: false,
});

const envelope = (data: unknown) => ({
  status: 'success',
  data,
});

// ---------------------------------------------------------
// Mock API implementation
// ---------------------------------------------------------

function fixture(role = 'owner') {
  request.mockImplementation(
    async (path: string, options: RequestInit = {}) => {
      const p = path.split('?')[0];

      const body = options.body
        ? JSON.parse(String(options.body))
        : {};

      if (p === '/restaurants/summary') {
        return envelope({
          total_restaurants: 1,
          active_restaurants: 1,
          inactive_restaurants: 0,
        });
      }

      if (p === '/restaurants') {
        return envelope(
          options.method === 'POST'
            ? r
            : page([r])
        );
      }

      if (p.endsWith('/membership')) {
        return envelope({
          ...actor,
          role,
        });
      }

      if (p.endsWith('/operating-hours')) {
        return envelope({
          operating_hours: null,
        });
      }

      if (p.endsWith('/settings')) {
        return envelope({
          ...emptyProfile,
          tax_enabled: false,
          tax_rate: 0,
        });
      }

      if (
        p === '/restaurants/r1' ||
        p.endsWith('/r1/status')
      ) {
        return envelope({
          ...r,
          ...body,
        });
      }

      if (p.endsWith('/staff/summary')) {
        return envelope({
          total_staff: 2,
          active_staff: 2,
          inactive_staff: 0,
          pending_invitations: 1,
        });
      }

      if (p.endsWith('/audit-events')) {
        return envelope(
          page([
            {
              id: 'e',
              action: 'role_updated',
              actor_user_id: 'u1',
              created_at: '2026-01-01',
              previous_values: {
                role: 'waiter',
              },
              new_values: {
                role: 'manager',
              },
            },
          ])
        );
      }

      if (p.endsWith('/invitations/accept')) {
        return envelope(member);
      }

      if (
        p.endsWith('/resend') ||
        (
          p.endsWith('/invitations') &&
          options.method === 'POST'
        )
      ) {
        return envelope({
          invitation,
          token: 'x'.repeat(43),
        });
      }

      if (
        p.endsWith('/revoke') ||
        p.endsWith('/invitations/i')
      ) {
        return envelope(invitation);
      }

      if (p.endsWith('/invitations')) {
        return envelope(page([invitation]));
      }

      if (p.endsWith('/staff')) {
        return envelope(page([member]));
      }

      if (p.includes('/staff/m')) {
        return envelope({
          ...member,
          ...body,
        });
      }

      throw new Error(
        'Unexpected mock path ' + path
      );
    }
  );
}

// ---------------------------------------------------------
// UI interaction helpers
// ---------------------------------------------------------

const click = (name: string) =>
  fireEvent.click(
    screen.getByRole('button', { name })
  );

const change = (
  label: string,
  value: string
) =>
  fireEvent.change(
    screen.getByLabelText(label, {
      exact: true,
    }),
    {
      target: { value },
    }
  );

async function called(
  path: string,
  method: string,
  body?: unknown
) {
  await waitFor(() =>
    expect(request).toHaveBeenCalledWith(
      path,
      expect.objectContaining({
        method,
        ...(body === undefined
          ? {}
          : {
              body: JSON.stringify(body),
            }),
      }),
      true
    )
  );
}

// ---------------------------------------------------------
// Page rendering helpers
// ---------------------------------------------------------

async function restaurant() {
  render(<Restaurants />);

  fireEvent.click(
    await screen.findByRole('button', {
      name: 'Manage restaurant',
    })
  );

  await screen.findByRole('heading', {
    name: 'Business profile',
  });
}

async function staff() {
  render(<Staff />);

  await screen.findByRole('option', {
    name: 'Test branch',
  });

  change('Restaurant', 'r1');

  await screen.findByText('Test worker');
}

// ---------------------------------------------------------
// Test setup
// ---------------------------------------------------------

beforeEach(() => {
  request.mockReset();

  fixture();

  vi.spyOn(window, 'confirm')
    .mockReturnValue(true);
});

// ---------------------------------------------------------
// TEST 1: Tax settings
// ---------------------------------------------------------

it(
  'saves tax settings with decimal precision',
  async () => {
    await restaurant();

    const heading = await screen.findByRole(
      'heading',
      {
        name: 'Business and tax settings',
      }
    );

    const form = within(
      heading.closest('form')!
    );

    fireEvent.click(
      form.getByLabelText('Enable tax')
    );

    fireEvent.change(
      form.getByLabelText('Tax percentage'),
      {
        target: {
          value: '18.25',
        },
      }
    );

    fireEvent.click(
      form.getByRole('button', {
        name: 'Save settings',
      })
    );

    await waitFor(() =>
      expect(request).toHaveBeenCalledWith(
        '/restaurants/r1/settings',
        expect.objectContaining({
          method: 'PATCH',
          body: expect.stringContaining(
            '18.25'
          ),
        }),
        true
      )
    );

    await screen.findByText(
      'Saved successfully.'
    );
  }
);

// ---------------------------------------------------------
// TEST 2: Operating hours — CORRECTED
// ---------------------------------------------------------

it(
  'edits and removes an operating interval',
  async () => {
    await restaurant();

    // Wait until the operating-hours form
    // has been rendered.
    const hoursHeading =
      await screen.findByRole('heading', {
        name: 'Weekly operating hours',
      });

    const hoursForm =
      hoursHeading.closest('form');

    expect(hoursForm).not.toBeNull();

    // The application uses full day names:
    // monday, tuesday, wednesday, etc.
    const monday = await within(
      hoursForm!
    ).findByText('monday', {
      exact: true,
    });

    const dayContainer =
      monday.parentElement?.parentElement;

    expect(dayContainer).not.toBeNull();
    expect(dayContainer).toBeDefined();

    const day = within(dayContainer!);

    // Monday initially has no operating hours.
    expect(
      day.getByLabelText('Closed')
    ).toBeChecked();

    // Open Monday.
    fireEvent.click(
      day.getByLabelText('Closed')
    );

    expect(
      day.getByLabelText('Closed')
    ).not.toBeChecked();

    // Add a second operating interval.
    fireEvent.click(
      day.getByRole('button', {
        name: 'Add interval',
      })
    );

    expect(
      day.getAllByLabelText('Opens')
    ).toHaveLength(2);

    // Remove the second interval.
    fireEvent.click(
      day.getAllByRole('button', {
        name: 'Remove',
      })[1]
    );

    expect(
      day.getAllByLabelText('Opens')
    ).toHaveLength(1);

    // Configure an overnight interval.
    fireEvent.change(
      day.getByLabelText('Opens'),
      {
        target: {
          value: '18:00',
        },
      }
    );

    fireEvent.change(
      day.getByLabelText('Closes'),
      {
        target: {
          value: '02:00',
        },
      }
    );

    fireEvent.click(
      day.getByLabelText('Next day')
    );

    expect(
      day.getByLabelText('Opens')
    ).toHaveValue('18:00');

    expect(
      day.getByLabelText('Closes')
    ).toHaveValue('02:00');

    expect(
      day.getByLabelText('Next day')
    ).toBeChecked();

    // Save the updated schedule.
    fireEvent.click(
      within(hoursForm!).getByRole(
        'button',
        {
          name: 'Save hours',
        }
      )
    );

    // Verify the complete expected API payload.
    const expectedWeek = emptyWeek();

    expectedWeek.monday = {
      is_closed: false,
      intervals: [
        {
          opens_at: '18:00',
          closes_at: '02:00',
          closes_next_day: true,
        },
      ],
    };

    await called(
      '/restaurants/r1/operating-hours',
      'PATCH',
      {
        operation: 'replace',
        operating_hours: expectedWeek,
      }
    );

    await screen.findByText(
      'Saved successfully.'
    );
  }
);

// ---------------------------------------------------------
// TEST 3: Close restaurant workspace
// ---------------------------------------------------------

it(
  'closes restaurant workspace',
  async () => {
    await restaurant();

    click('Close');

    expect(
      screen.queryByRole('heading', {
        name: 'Business profile',
      })
    ).toBeNull();
  }
);

// ---------------------------------------------------------
// TEST 4: Cancel restaurant status mutation
// ---------------------------------------------------------

it(
  'cancels restaurant status mutation',
  async () => {
    await restaurant();

    vi.mocked(window.confirm)
      .mockReturnValue(false);

    click('Deactivate restaurant');

    const statusMutation =
      request.mock.calls.some(
        ([path, options]) =>
          path.endsWith('/status') &&
          options.method === 'PATCH'
      );

    expect(statusMutation).toBe(false);
  }
);

// ---------------------------------------------------------
// TEST 5: Staff filtering
// ---------------------------------------------------------

it(
  'filters staff by role and search',
  async () => {
    await staff();

    change('Role', 'waiter');

    change('Search', 'worker');

    await called(
      '/restaurants/r1/staff?page=1&limit=20&role=waiter&status=all&search=worker',
      'GET'
    );
  }
);

// ---------------------------------------------------------
// TEST 6: Close staff profile
// ---------------------------------------------------------

it(
  'closes staff profile',
  async () => {
    await staff();

    click('View profile');

    await screen.findByRole('heading', {
      name: 'Staff profile',
    });

    click('Close profile');

    expect(
      screen.queryByRole('heading', {
        name: 'Staff profile',
      })
    ).toBeNull();
  }
);

// ---------------------------------------------------------
// TEST 7: Copy invitation token
// ---------------------------------------------------------

it(
  'copies issued invitation token',
  async () => {
    const writeText = vi
      .fn()
      .mockResolvedValue(undefined);

    const old = Object.getOwnPropertyDescriptor(
      navigator,
      'clipboard'
    );

    Object.defineProperty(
      navigator,
      'clipboard',
      {
        configurable: true,
        value: {
          writeText,
        },
      }
    );

    try {
      await staff();

      click('invitations');

      await screen.findByText(
        'invite@example.com'
      );

      change(
        'Email',
        'new@example.com'
      );

      click('Create invitation');

      fireEvent.click(
        await screen.findByRole('button', {
          name: 'Copy token',
        })
      );

      await screen.findByText(
        'Token copied.'
      );

      expect(writeText)
        .toHaveBeenCalledWith(
          'x'.repeat(43)
        );
    } finally {
      if (old) {
        Object.defineProperty(
          navigator,
          'clipboard',
          old
        );
      } else {
        Reflect.deleteProperty(
          navigator,
          'clipboard'
        );
      }
    }
  }
);
