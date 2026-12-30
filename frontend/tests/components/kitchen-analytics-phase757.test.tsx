import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Analytics from "@/components/kitchen/Analytics";
import { get } from "@/lib/kitchen-display";

vi.mock("@/lib/kitchen-display", () => ({
  get: vi.fn(),
}));

const api = vi.mocked(get);
const base = "/restaurants/test/kitchen";

const stations = [
  { id: "station-1", name: "Main Kitchen" },
  { id: "station-2", name: "Beverages" },
];

const metrics = {
  target_minutes: 20,
  stations: [
    {
      station_id: "station-1",
      completed: 5,
      average_seconds: 120,
      overdue: 2,
      completed_over_target: 1,
    },
    {
      station_id: "station-2",
      completed: 0,
      average_seconds: null,
      overdue: 0,
      completed_over_target: 0,
    },
  ],
};

const events = {
  items: [
    {
      id: "event-1",
      ticket_id: "ticket-1",
      event_type: "priority",
      actor_user_id: "actor-1",
      created_at: "2026-01-01T10:00:00Z",
      details: { previous: 0, priority: 80 },
    },
  ],
  has_next: true,
};

function show(manager = true) {
  return render(
    <Analytics
      base={base}
      manager={manager}
      stations={stations}
    />,
  );
}

beforeEach(() => {
  api.mockReset();
  api.mockImplementation(async (path) =>
    (path.endsWith("/analytics") ? metrics : events) as never,
  );
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("Phase 7.5-7.7 kitchen analytics", () => {
  it("renders target and station metrics", async () => {
    show();

    expect(await screen.findByText(/Current target: 20/))
      .toBeTruthy();

    expect(screen.getByText("Main Kitchen", {
      selector: "h3",
    })).toBeTruthy();

    expect(screen.getByText(/Completed: 5/))
      .toBeTruthy();

    expect(screen.getByText(/2.00 min/))
      .toBeTruthy();

    expect(screen.getByText(/Open overdue: 2/))
      .toBeTruthy();
  });

  it("handles unavailable preparation duration", async () => {
    show();

    expect(await screen.findByText(/Not available/))
      .toBeTruthy();
  });

  it("renders audit event and recorded actor", async () => {
    show();

    expect(await screen.findByText("Actor: actor-1"))
      .toBeTruthy();

    expect(screen.getByText("Ticket: ticket-1"))
      .toBeTruthy();

    expect(screen.getByText(/"previous":0/))
      .toBeTruthy();

    expect(screen.getByText(/"priority":80/))
      .toBeTruthy();
  });

  it("does not request audit data for non-managers", async () => {
    show(false);

    await screen.findByText(/Current target: 20/);

    expect(screen.queryByText("Ticket audit history"))
      .toBeNull();

    expect(api.mock.calls.some(
      ([path]) => path.includes("/audit"),
    )).toBe(false);
  });

  it("filters audit history by station", async () => {
    show();

    await screen.findByText("Actor: actor-1");

    fireEvent.change(
      screen.getByLabelText("Audit station"),
      { target: { value: "station-2" } },
    );

    await waitFor(() => {
      expect(api.mock.calls.some(
        ([path]) => path.includes("station_id=station-2"),
      )).toBe(true);
    });
  });

  it("filters and clears ticket ID", async () => {
    show();

    await screen.findByText("Actor: actor-1");

    const input = screen.getByLabelText("Ticket ID");
    const button = screen.getByRole("button", {
      name: "Filter",
    });

    fireEvent.change(input, {
      target: { value: "ticket-1" },
    });

    fireEvent.click(button);

    await waitFor(() => {
      expect(api.mock.calls.some(
        ([path]) => path.includes("ticket_id=ticket-1"),
      )).toBe(true);
    });

    await screen.findByText("Actor: actor-1");

    api.mockClear();

    fireEvent.change(input, {
      target: { value: "" },
    });

    fireEvent.click(button);

    await waitFor(() => {
      expect(api.mock.calls.some(
        ([path]) =>
          path.includes("/audit?") &&
          !path.includes("ticket_id="),
      )).toBe(true);
    });
  });

  it("supports next and previous audit pages", async () => {
    show();

    await screen.findByText("Actor: actor-1");

    fireEvent.click(
      screen.getByRole("button", { name: "Next" }),
    );

    await waitFor(() => {
      expect(api.mock.calls.some(
        ([path]) => path.includes("offset=50"),
      )).toBe(true);
    });

    api.mockClear();

    fireEvent.click(
      screen.getByRole("button", { name: "Previous" }),
    );

    await waitFor(() => {
      expect(api.mock.calls.some(
        ([path]) => path.includes("offset=0"),
      )).toBe(true);
    });
  });

  it("handles backend failures", async () => {
    api.mockRejectedValue(new Error("Backend unavailable"));

    show();

    const alert = await screen.findByRole("alert");

    expect(alert.textContent)
      .toContain("Backend unavailable");

    expect(screen.queryByText(/Completed: 5/))
      .toBeNull();
  });
});