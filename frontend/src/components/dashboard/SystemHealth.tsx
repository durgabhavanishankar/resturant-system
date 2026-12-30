
"use client";

import { useEffect, useRef, useState } from "react";

import {
  Server,
  Database,
  ShieldCheck,
  RefreshCw,
  LoaderCircle,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";

import {
  getApiHealth,
  getDatabaseHealth,
  getCurrentUser,
} from "@/lib/api";

type HealthStatus =
  | "checking"
  | "connected"
  | "failed";

interface HealthState {
  api: HealthStatus;
  database: HealthStatus;
  auth: HealthStatus;
}

const INITIAL_HEALTH: HealthState = {
  api: "checking",
  database: "checking",
  auth: "checking",
};

async function fetchSystemHealth(): Promise<HealthState> {
  const [api, database, auth] =
    await Promise.allSettled([
      getApiHealth(),
      getDatabaseHealth(),
      getCurrentUser(),
    ] as const);

  return {
    api:
      api.status === "fulfilled" &&
      api.value.status === "healthy"
        ? "connected"
        : "failed",

    database:
      database.status === "fulfilled" &&
      database.value.status === "connected"
        ? "connected"
        : "failed",

    auth:
      auth.status === "fulfilled" &&
      auth.value.authenticated === true
        ? "connected"
        : "failed",
  };
}

export default function SystemHealth() {
  const [health, setHealth] =
    useState<HealthState>(INITIAL_HEALTH);

  const [checking, setChecking] = useState(true);

  const requestId = useRef(0);

  // Automatically check system health on mount.
  useEffect(() => {
    const currentRequest = ++requestId.current;
    let active = true;

    void fetchSystemHealth().then((result) => {
      if (
        active &&
        currentRequest === requestId.current
      ) {
        setHealth(result);
        setChecking(false);
      }
    });

    return () => {
      active = false;
      requestId.current += 1;
    };
  }, []);

  // Manual refresh initiated by the user.
  async function handleRefresh() {
    if (checking) return;

    const currentRequest = ++requestId.current;

    setChecking(true);
    setHealth(INITIAL_HEALTH);

    const result = await fetchSystemHealth();

    if (currentRequest === requestId.current) {
      setHealth(result);
      setChecking(false);
    }
  }

  const services = [
    {
      label: "FastAPI Backend",
      description: "Application API",
      icon: Server,
      status: health.api,
    },
    {
      label: "PostgreSQL Database",
      description: "Supabase database",
      icon: Database,
      status: health.database,
    },
    {
      label: "Authentication",
      description: "Backend token verification",
      icon: ShieldCheck,
      status: health.auth,
    },
  ];

  return (
    <section
      className="rounded-2xl border border-slate-200 bg-white p-6"
      aria-busy={checking}
    >
      <div className="mb-6 flex items-center justify-between">
        <div>
          <h2 className="font-semibold text-slate-900">
            System Health
          </h2>

          <p className="mt-1 text-xs text-slate-500">
            Live connectivity verification
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleRefresh()}
          disabled={checking}
          aria-label="Refresh system health"
          title="Refresh system health"
          className="rounded-lg border border-slate-200 p-2 text-slate-500 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={17}
            className={
              checking ? "animate-spin" : ""
            }
          />
        </button>
      </div>

      <div
        className="space-y-5"
        aria-live="polite"
      >
        {services.map((service) => {
          const Icon = service.icon;

          return (
            <div
              key={service.label}
              className="flex items-center gap-3"
            >
              <div className="rounded-xl bg-slate-100 p-3 text-slate-600">
                <Icon size={20} />
              </div>

              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-900">
                  {service.label}
                </p>

                <p className="mt-1 text-xs text-slate-500">
                  {service.description}
                </p>
              </div>

              {service.status === "checking" && (
                <div className="flex items-center gap-1 text-xs text-slate-500">
                  <LoaderCircle
                    size={17}
                    className="animate-spin"
                  />
                  <span>Checking</span>
                </div>
              )}

              {service.status === "connected" && (
                <div className="flex items-center gap-1 text-xs text-emerald-600">
                  <CheckCircle2 size={17} />
                  <span>Connected</span>
                </div>
              )}

              {service.status === "failed" && (
                <div className="flex items-center gap-1 text-xs text-red-600">
                  <AlertCircle size={17} />
                  <span>Failed</span>
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div className="mt-6 border-t border-slate-100 pt-4">
        <p className="text-xs text-slate-400">
          {checking
            ? "Verifying system connectivity..."
            : "System connectivity check completed."}
        </p>
      </div>
    </section>
  );
}
