
"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

import {
  Menu,
  LogOut,
  LoaderCircle,
} from "lucide-react";

import { createClient } from "@/lib/supabase/client";

interface HeaderProps {
  email: string;
  onMenuClick: () => void;
}

export default function Header({
  email,
  onMenuClick,
}: HeaderProps) {
  const router = useRouter();

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleLogout() {
    setLoading(true);
    setError("");

    try {
      const supabase = createClient();

      const { error: logoutError } =
        await supabase.auth.signOut({
          scope: "local",
        });

      if (logoutError) {
        throw logoutError;
      }

      router.replace("/login");
      router.refresh();
    } catch {
      setError("Unable to sign out. Please retry.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
      <div className="flex h-20 items-center justify-between gap-4 px-5 lg:px-8">
        <div className="flex items-center gap-3">
          <button
            onClick={onMenuClick}
            aria-label="Open navigation"
            className="rounded-lg p-2 hover:bg-slate-100 lg:hidden"
          >
            <Menu size={24} />
          </button>

          <div>
            <p className="text-xs text-slate-500">
              Workspace
            </p>

            <h2 className="font-semibold text-slate-900">
              Dashboard
            </h2>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-orange-100 font-bold text-orange-700">
            {email.charAt(0).toUpperCase() || "U"}
          </div>

          <div className="hidden max-w-48 sm:block">
            <p className="truncate text-sm font-semibold">
              {email}
            </p>

            <p className="text-xs text-slate-500">
              Authenticated user
            </p>
          </div>

          <button
            onClick={handleLogout}
            disabled={loading}
            aria-label="Sign out"
            title="Sign out"
            className="rounded-lg border border-slate-200 p-2.5 text-slate-600 hover:bg-slate-100"
          >
            {loading ? (
              <LoaderCircle
                size={19}
                className="animate-spin"
              />
            ) : (
              <LogOut size={19} />
            )}
          </button>
        </div>
      </div>

      {error && (
        <p
          role="alert"
          className="px-5 pb-3 text-sm text-red-600"
        >
          {error}
        </p>
      )}
    </header>
  );
}