import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";

export default defineConfig({
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },

  test: {
    environment: "jsdom",

    globals: true,

    include: [
      "tests/unit/**/*.test.ts",
      "tests/components/**/*.test.tsx",
    ],

    exclude: [
      "node_modules/**",
      ".next/**",
      "coverage/**",
      "tests/e2e/**",
      "playwright-report/**",
      "test-results/**",
    ],

    setupFiles: ["./tests/setup.ts"],

    clearMocks: true,
    restoreMocks: true,

    testTimeout: 15000,
    hookTimeout: 15000,

    coverage: {
      enabled: false,

      provider: "v8",

      reportsDirectory: "./coverage",

      clean: true,
      cleanOnRerun: true,

      include: [
        "src/lib/analytics.ts",
        "src/lib/analytics-export.ts",
        "src/components/analytics/**/*.tsx",
        "src/app/dashboard/analytics/page.tsx",
        // API and utility modules
        "src/lib/api.ts",
        "src/lib/billing.ts",
        "src/lib/finance.ts",
        "src/components/finance/**/*.tsx",
        "src/app/dashboard/payments/page.tsx",
        "src/components/billing/**/*.tsx",
        "src/app/dashboard/billing/page.tsx",
        "src/lib/kitchen-display.ts",
        "src/app/dashboard/kitchen/**/page.tsx",
        "src/app/dashboard/waiter/page.tsx",
        "src/components/kitchen/**/*.tsx",
        "src/lib/restaurants.ts",
        "src/lib/staff.ts",
        "src/lib/tables.ts",
        "src/lib/menu.ts",
        "src/app/dashboard/menu/page.tsx",
        "src/components/menu/**/*.tsx",

        // Dashboard components
        "src/components/dashboard/Sidebar.tsx",
        "src/components/dashboard/Header.tsx",
        "src/components/dashboard/SystemHealth.tsx",

        // Authentication
        "src/app/login/page.tsx",

        // Restaurant management
        "src/app/dashboard/restaurants/page.tsx",

        // Staff management
        "src/app/dashboard/staff/page.tsx",

        // Table management
        "src/app/dashboard/tables/page.tsx",

        // Public customer ordering page
        "src/app/order/**/page.tsx",
        "src/components/public-menu/**/*.tsx",
        "src/components/ordering/**/*.tsx",
        "src/app/dashboard/orders/page.tsx",
      ],

      exclude: [
        "node_modules/**",
        ".next/**",
        "coverage/**",
        "tests/**",
        "**/*.test.ts",
        "**/*.test.tsx",
        "**/*.spec.ts",
        "**/*.spec.tsx",
        "**/*.d.ts",
      ],

      reporter: [
        "text",
        "html",
        "json",
        "json-summary",
      ],

      reportOnFailure: true,
    },
  },
});
