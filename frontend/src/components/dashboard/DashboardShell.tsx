
"use client";

import { useState, type ReactNode } from "react";

import Sidebar from "./Sidebar";
import Header from "./Header";

interface DashboardShellProps {
  children: ReactNode;
  email: string;
}

export default function DashboardShell({
  children,
  email,
}: DashboardShellProps) {
  const [sidebarOpen, setSidebarOpen] =
    useState(false);

  return (
    <div className="min-h-screen min-w-0 w-full bg-slate-50">
      <Sidebar
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
      />

      <div className="min-w-0 w-full max-w-full lg:pl-64">
        <Header
          email={email}
          onMenuClick={() => setSidebarOpen(true)}
        />

        <main className="min-w-0 w-full max-w-full p-3 sm:p-5 lg:p-8">
          {children}
        </main>
      </div>
    </div>
  );
}