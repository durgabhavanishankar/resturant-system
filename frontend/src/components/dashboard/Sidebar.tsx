"use client";

import { useEffect, useState } from "react";
import { billing, manager } from "@/lib/billing";
import Link from "next/link";
import { usePathname } from "next/navigation";

import {
  Utensils,
  LayoutDashboard,
  Building2,
  Grid2X2,
  BookOpen,
  ClipboardList,
  ChefHat,
  CreditCard,
  Receipt,
  Users,
  ChartColumn,
  Settings,
  LockKeyhole,
  X,
} from "lucide-react";

const navigation = [
  {
    label: "Dashboard",
    href: "/dashboard",
    icon: LayoutDashboard,
    enabled: true,
  },
  {
    label: "Restaurants",
    href: "/dashboard/restaurants",
    enabled: true,
    icon: Building2,
  },
  {
    label: "Table Management",
    href: "/dashboard/tables",
    enabled: true,
    icon: Grid2X2,
  },
  {
    label: "Menu Management",
    href: "/dashboard/menu",
    enabled: true,
    icon: BookOpen,
  },
  {
    label: "Live Orders",
    href: "/dashboard/orders",
    enabled: true,
    icon: ClipboardList,
  },
  {
    label: "Kitchen Display",
    href: "/dashboard/kitchen",
    enabled: true,
    icon: ChefHat,
  },
  { label: "Kitchen Management", href: "/dashboard/kitchen/stations", enabled: true, icon: Settings },
  { label: "Waiter Service", href: "/dashboard/waiter", enabled: true, icon: ClipboardList },
  {
    label: "Payments",
    href: "/dashboard/payments",
    enabled: true,
    icon: CreditCard,
  },
  {
    label: "Billing & Invoices",
    href: "/dashboard/billing",
    enabled: true,
    icon: Receipt,
  },
  {
    label: "Staff Management",
    href: "/dashboard/staff",
    enabled: true,
    icon: Users,
  },
  {
    label: "Reports",
    href: "/dashboard/analytics",
    enabled: true,
    icon: ChartColumn,
  },
  {
    label: "Settings",
    icon: Settings,
  },
];

interface SidebarProps {
  open: boolean;
  onClose: () => void;
}

export default function Sidebar({
  open,
  onClose,
}: SidebarProps) {
  const pathname = usePathname();
  const [reportsAllowed, setReportsAllowed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    async function check() {
      try {
        for (let page = 1; page <= 10000; page++) {
          const result = await billing<{items: {id:string; is_active:boolean}[]; total:number}>(`/restaurants?status=all&page=${page}&limit=100`, 'GET', undefined, controller.signal);
          for (const venue of result.items) {
            if (!venue.is_active) continue;
            const membership = await billing<{role:string; is_active:boolean}>(`/restaurants/${encodeURIComponent(venue.id)}/membership`, 'GET', undefined, controller.signal);
            if (membership.is_active && manager(membership.role)) {
              if (!controller.signal.aborted) setReportsAllowed(true);
              return;
            }
          }
          if (result.items.length < 100 || page * 100 >= result.total) return;
        }
      } catch { /* Fail closed; API authorization remains authoritative. */ }
    }
    void check();
    return () => controller.abort();
  }, []);

  return (
    <>
      {open && (
        <button
          aria-label="Close navigation"
          onClick={onClose}
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col bg-slate-950 text-white transition-transform lg:translate-x-0 ${
          open
            ? "translate-x-0"
            : "-translate-x-full"
        }`}
      >
        <div className="flex h-20 items-center gap-3 border-b border-slate-800 px-5">
          <div className="rounded-xl bg-orange-600 p-2.5">
            <Utensils size={24} />
          </div>

          <div>
            <h1 className="font-bold">
              RestaurantOS
            </h1>

            <p className="text-[10px] text-slate-400">
              Management Suite
            </p>
          </div>

          <button
            aria-label="Close sidebar"
            onClick={onClose}
            className="ml-auto lg:hidden"
          >
            <X size={20} />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto p-3">
          <p className="mb-3 px-3 pt-3 text-xs font-semibold tracking-wider text-slate-500">
            WORKSPACE
          </p>

          <div className="space-y-1">
            {navigation.map((item) => {
              if (item.label === "Reports" && !reportsAllowed) return null;
              const Icon = item.icon;

              if (item.enabled && item.href) {
                const active =
                  pathname === item.href || (item.href !== "/dashboard" && pathname.startsWith(item.href + "/"));

                return (
                  <Link
                    key={item.label}
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    onClick={onClose}
                    className={`flex items-center gap-3 rounded-lg px-3 py-3 text-sm font-medium ${
                      active
                        ? "bg-orange-600 text-white"
                        : "text-slate-300 hover:bg-slate-800"
                    }`}
                  >
                    <Icon size={19} />
                    {item.label}
                  </Link>
                );
              }

              return (
                <div
                  key={item.label}
                  aria-disabled="true"
                  title="Available in a later development phase"
                  className="flex items-center gap-3 rounded-lg px-3 py-3 text-sm text-slate-500"
                >
                  <Icon size={19} />

                  <span>{item.label}</span>

                  <LockKeyhole
                    size={12}
                    className="ml-auto"
                  />
                </div>
              );
            })}
          </div>
        </nav>

        <div className="border-t border-slate-800 p-5">
          <p className="text-xs text-slate-500">
            RestaurantOS v1.0.0
          </p>

          <p className="mt-1 text-xs text-slate-400">
            Development environment
          </p>
        </div>
      </aside>
    </>
  );
}
