
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseEnv } from "node:util";

const BASE_DIR = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  ".."
);

const envPath = path.join(BASE_DIR, ".env.local");
const examplePath = path.join(BASE_DIR, ".env.example");

console.log("=".repeat(75));
console.log("RESTAURANT SYSTEM - FRONTEND ENVIRONMENT VERIFICATION");
console.log("=".repeat(75));

if (!fs.existsSync(envPath)) {
  console.error("FAIL: .env.local not found.");
  process.exit(1);
}

let values;

try {
  values = parseEnv(
    fs.readFileSync(envPath, "utf8")
  );
} catch {
  console.error("FAIL: Unable to parse .env.local.");
  process.exit(1);
}

const requiredVariables = [
  "NEXT_PUBLIC_SUPABASE_URL",
  "NEXT_PUBLIC_SUPABASE_ANON_KEY",
  "NEXT_PUBLIC_API_URL",
];

const placeholders = [
  "your_project_ref",
  "your_actual",
  "your_existing",
  "replace_me",
  "changeme",
];

function configured(value) {
  return (
    typeof value === "string" &&
    value.trim().length > 0 &&
    !placeholders.some((item) =>
      value.toLowerCase().includes(item)
    )
  );
}

function validUrl(value, httpsRequired = false) {
  try {
    const url = new URL(value);

    return (
      (httpsRequired
        ? url.protocol === "https:"
        : ["http:", "https:"].includes(url.protocol)) &&
      !url.username &&
      !url.password
    );
  } catch {
    return false;
  }
}

function isPublicSupabaseKey(key) {
  if (!configured(key)) {
    return false;
  }

  if (key.startsWith("sb_publishable_")) {
    return true;
  }

  try {
    const parts = key.split(".");

    if (parts.length !== 3) {
      return false;
    }

    const payload = JSON.parse(
      Buffer.from(parts[1], "base64url").toString("utf8")
    );

    return payload.role === "anon";
  } catch {
    return false;
  }
}

const sensitiveNames = Object.keys(values).filter(
  (name) =>
    name.startsWith("NEXT_PUBLIC_") &&
    /PASSWORD|SECRET|SERVICE_ROLE|DATABASE_URL|PRIVATE_KEY|ACCESS_TOKEN/i.test(
      name
    )
);

const checks = [
  {
    label: "Frontend environment template exists",
    passed: fs.existsSync(examplePath),
  },

  ...requiredVariables.map((name) => ({
    label: `${name} configured`,
    passed: configured(values[name]),
  })),

  {
    label: "Supabase HTTPS URL valid",
    passed: validUrl(
      values.NEXT_PUBLIC_SUPABASE_URL,
      true
    ),
  },

  {
    label: "Supabase key is public or anonymous",
    passed: isPublicSupabaseKey(
      values.NEXT_PUBLIC_SUPABASE_ANON_KEY
    ),
  },

  {
    label: "Backend API URL valid",
    passed: validUrl(
      values.NEXT_PUBLIC_API_URL
    ),
  },

  {
    label: "No suspicious public secret variable names",
    passed: sensitiveNames.length === 0,
  },
];

for (const check of checks) {
  console.log(
    `${check.label.padEnd(58)} ${
      check.passed ? "PASS" : "FAIL"
    }`
  );
}

if (sensitiveNames.length > 0) {
  console.log(
    "Review suspicious variable names:",
    sensitiveNames.join(", ")
  );
}

const passedCount = checks.filter(
  (check) => check.passed
).length;

console.log("-".repeat(75));
console.log(`Checks passed: ${passedCount}/${checks.length}`);

if (checks.every((check) => check.passed)) {
  console.log(
    "SUCCESS: Frontend environment verification passed."
  );

  process.exitCode = 0;
} else {
  console.log(
    "FAIL: Frontend environment requires review."
  );

  process.exitCode = 1;
}