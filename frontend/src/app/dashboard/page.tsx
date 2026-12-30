
import {
  IndianRupee,
  ClipboardList,
  Grid2X2,
  CreditCard,
  ChartNoAxesCombined,
  ArrowRight,
  CheckCircle2,
} from "lucide-react";

import SystemHealth from "@/components/dashboard/SystemHealth";

const metrics = [
  {
    title: "Today's Revenue",
    icon: IndianRupee,
    color: "bg-emerald-50 text-emerald-600",
  },
  {
    title: "Active Orders",
    icon: ClipboardList,
    color: "bg-blue-50 text-blue-600",
  },
  {
    title: "Occupied Tables",
    icon: Grid2X2,
    color: "bg-violet-50 text-violet-600",
  },
  {
    title: "Pending Payments",
    icon: CreditCard,
    color: "bg-orange-50 text-orange-600",
  },
];

export default function DashboardPage() {
  return (
    <div className="space-y-7">
      <section className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 lg:text-3xl">
            Restaurant Overview
          </h1>

          <p className="mt-2 text-sm text-slate-500">
            Monitor your restaurant operations in one
            place.
          </p>
        </div>

        <div className="rounded-lg border border-orange-200 bg-orange-50 px-4 py-2 text-sm font-medium text-orange-700">
          Phase 1 — Foundation
        </div>
      </section>

      <section className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-4">
        {metrics.map((metric) => {
          const Icon = metric.icon;

          return (
            <article
              key={metric.title}
              className="rounded-2xl border border-slate-200 bg-white p-5"
            >
              <div className="flex items-center justify-between gap-3">
                <p className="text-sm font-medium text-slate-500">
                  {metric.title}
                </p>

                <div
                  className={`rounded-xl p-3 ${metric.color}`}
                >
                  <Icon size={21} />
                </div>
              </div>

              <p className="mt-5 text-3xl font-bold text-slate-900">
                —
              </p>

              <p className="mt-2 text-xs text-slate-400">
                Awaiting module setup
              </p>
            </article>
          );
        })}
      </section>

      <section className="grid grid-cols-1 gap-6 xl:grid-cols-5">
        <article className="rounded-2xl border border-slate-200 bg-white p-6 xl:col-span-3">
          <h2 className="font-semibold">
            Order Activity
          </h2>

          <p className="mt-1 text-xs text-slate-500">
            Restaurant order performance
          </p>

          <div className="flex min-h-64 flex-col items-center justify-center text-center">
            <div className="rounded-2xl bg-slate-100 p-5 text-slate-400">
              <ChartNoAxesCombined size={35} />
            </div>

            <h3 className="mt-5 font-medium text-slate-700">
              No order data available
            </h3>

            <p className="mt-2 max-w-xs text-sm text-slate-400">
              Order analytics will become available
              when order management is implemented.
            </p>
          </div>
        </article>

        <div className="xl:col-span-2">
          <SystemHealth />
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-6">
        <div className="flex flex-wrap items-center gap-4">
          <div className="rounded-xl bg-emerald-50 p-4 text-emerald-600">
            <CheckCircle2 size={26} />
          </div>

          <div className="flex-1">
            <h2 className="font-semibold">
              Application Foundation
            </h2>

            <p className="mt-1 text-sm text-slate-500">
              Authentication, database connectivity
              and API integration are ready for
              frontend verification.
            </p>
          </div>

          <div className="flex items-center gap-2 text-sm font-medium text-orange-600">
            Phase 1 Setup
            <ArrowRight size={16} />
          </div>
        </div>
      </section>
    </div>
  );
}