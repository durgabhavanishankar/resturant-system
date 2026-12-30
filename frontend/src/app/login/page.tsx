"use client";

import { useState, useSyncExternalStore, type FormEvent } from "react";
import { useRouter } from "next/navigation";

import {
  Utensils,
  Eye,
  EyeOff,
  LoaderCircle,
  CheckCircle2,
  ShieldCheck,
  ArrowRight,
} from "lucide-react";

import { createClient } from "@/lib/supabase/client";

const subscribeHydration = () => () => {};
const getClientSnapshot = () => true;
const getServerSnapshot = () => false;

export default function LoginPage() {
  const router = useRouter();
  const hydrated = useSyncExternalStore(
    subscribeHydration,
    getClientSnapshot,
    getServerSnapshot
  );

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] =
    useState(false);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleLogin(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    if (!hydrated || loading) return;

    setError("");
    setLoading(true);

    try {
      const supabase = createClient();

      const { error: authError } =
        await supabase.auth.signInWithPassword({
          email: email.trim(),
          password,
        });

      if (authError) {
        setError(
          "Unable to sign in. Check your credentials and try again."
        );
        return;
      }

      router.replace("/dashboard");
      router.refresh();
    } catch {
      setError(
        "Authentication service is unavailable. Please try again."
      );
    } finally {
      setLoading(false);
    }
  }

  const features = [
    "Smart QR table ordering",
    "Real-time kitchen management",
    "Seamless digital billing",
    "Centralized restaurant operations",
  ];

  return (
    <main className="min-h-screen bg-white lg:grid lg:grid-cols-2">
      <section className="relative hidden overflow-hidden bg-slate-950 p-12 text-white lg:flex lg:flex-col">
        <div className="absolute -bottom-48 -right-48 h-[600px] w-[600px] rounded-full bg-slate-800/50" />

        <div className="relative flex items-center gap-3">
          <div className="rounded-xl bg-orange-600 p-3">
            <Utensils size={25} />
          </div>

          <div>
            <h1 className="text-xl font-bold">
              RestaurantOS
            </h1>

            <p className="text-xs text-slate-400">
              Restaurant Management Suite
            </p>
          </div>
        </div>

        <div className="relative my-auto max-w-xl">
          <h2 className="text-5xl font-bold leading-tight">
            Run your restaurant.
            <span className="mt-2 block text-orange-400">
              Without complexity.
            </span>
          </h2>

          <p className="mt-6 text-lg leading-relaxed text-slate-400">
            One intelligent platform for managing your
            restaurant operations, orders, kitchen and
            payments.
          </p>

          <div className="mt-10 space-y-5">
            {features.map((feature) => (
              <div
                key={feature}
                className="flex items-center gap-3"
              >
                <CheckCircle2
                  size={21}
                  className="text-orange-400"
                />

                <span className="text-slate-200">
                  {feature}
                </span>
              </div>
            ))}
          </div>
        </div>

        <p className="relative text-sm text-slate-500">
          © {new Date().getFullYear()} RestaurantOS
        </p>
      </section>

      <section className="flex min-h-screen items-center justify-center px-6 py-12">
        <div className="w-full max-w-md">
          <div className="mb-10 flex items-center gap-3 lg:hidden">
            <div className="rounded-xl bg-orange-600 p-3 text-white">
              <Utensils size={25} />
            </div>

            <span className="text-xl font-bold">
              RestaurantOS
            </span>
          </div>

          <h2 className="text-3xl font-bold tracking-tight text-slate-900">
            Welcome back
          </h2>

          <p className="mt-3 text-slate-500">
            Sign in to your restaurant workspace.
          </p>

          {error && (
            <div
              role="alert"
              className="mt-6 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
            >
              {error}
            </div>
          )}

          <form
            onSubmit={handleLogin}
            className="mt-8 space-y-6"
          >
            <div>
              <label
                htmlFor="email"
                className="mb-2 block text-sm font-medium text-slate-700"
              >
                Email address
              </label>

              <input
                id="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                disabled={!hydrated || loading}
                onChange={(event) =>
                  setEmail(event.target.value)
                }
                placeholder="you@example.com"
                className="w-full rounded-xl border border-slate-300 px-4 py-3.5 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-100"
              />
            </div>

            <div>
              <label
                htmlFor="password"
                className="mb-2 block text-sm font-medium text-slate-700"
              >
                Password
              </label>

              <div className="relative">
                <input
                  id="password"
                  type={
                    showPassword ? "text" : "password"
                  }
                  autoComplete="current-password"
                  required
                  value={password}
                  disabled={!hydrated || loading}
                  onChange={(event) =>
                    setPassword(event.target.value)
                  }
                  placeholder="Enter your password"
                  className="w-full rounded-xl border border-slate-300 px-4 py-3.5 pr-12 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-100"
                />

                <button
                  type="button"
                  disabled={!hydrated || loading}
                  aria-label={
                    showPassword
                      ? "Hide password"
                      : "Show password"
                  }
                  onClick={() =>
                    setShowPassword(!showPassword)
                  }
                  className="absolute right-4 top-1/2 -translate-y-1/2 text-slate-500"
                >
                  {showPassword ? (
                    <EyeOff size={19} />
                  ) : (
                    <Eye size={19} />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={!hydrated || loading}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-orange-600 px-4 py-3.5 font-semibold text-white transition hover:bg-orange-700 disabled:opacity-60"
            >
              {loading ? (
                <>
                  <LoaderCircle
                    size={20}
                    className="animate-spin"
                  />
                  Signing in...
                </>
              ) : (
                <>
                  Sign in
                  <ArrowRight size={18} />
                </>
              )}
            </button>
          </form>

          <div className="mt-8 flex items-center justify-center gap-2 text-xs text-slate-500">
            <ShieldCheck size={17} />
            Secure authentication powered by Supabase
          </div>
        </div>
      </section>
    </main>
  );
}