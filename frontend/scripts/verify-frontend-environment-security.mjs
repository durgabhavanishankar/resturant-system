import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseEnv } from "node:util";
import { spawnSync } from "node:child_process";

// ==================================================
// CONFIGURATION
// ==================================================

const SCRIPT_DIR = path.dirname(
  fileURLToPath(import.meta.url),
);

const FRONTEND_DIR = path.resolve(SCRIPT_DIR, "..");

const BACKEND_DIR = path.resolve(
  FRONTEND_DIR,
  "../backend",
);

const ENV_PATH = path.join(
  FRONTEND_DIR,
  ".env.local",
);

const TEMPLATE_PATH = path.join(
  FRONTEND_DIR,
  ".env.example",
);

const BACKEND_ENV_PATH = path.join(
  BACKEND_DIR,
  ".env",
);

const EXPECTED_CHECKS = 40;

const REQUIRED_VARIABLES = [
  "NEXT_PUBLIC_SUPABASE_URL",
  "NEXT_PUBLIC_SUPABASE_ANON_KEY",
  "NEXT_PUBLIC_API_URL",
];

const APPROVED_PUBLIC_VARIABLES = new Set(
  REQUIRED_VARIABLES,
);

const PUBLIC_KEY_TYPES = new Set([
  "publishable",
  "legacy-anon",
]);

const SENSITIVE_NAME_PATTERN =
  /PASSWORD|SECRET|SERVICE_ROLE|DATABASE_URL|PRIVATE_KEY|ACCESS_TOKEN|JWT_SECRET/i;

const PLACEHOLDER_PATTERN =
  /your[_ -]|replace[_ -]?me|change[_ -]?me|placeholder|example\.com|<[^>]+>/i;

const ENVIRONMENT_FILES = [
  ".env",
  ".env.local",
  ".env.development",
  ".env.development.local",
  ".env.production",
  ".env.production.local",
  ".env.test",
  ".env.test.local",
];

// ==================================================
// SECURITY AUDIT CLASS
// ==================================================

class SecurityAudit {
  constructor() {
    this.passed = 0;
    this.failed = 0;
  }

  section(title) {
    console.log("");
    console.log(title);
    console.log("-".repeat(60));
  }

  check(name, condition) {
    if (condition) {
      this.passed += 1;
      console.log(`PASS: ${name}`);
    } else {
      this.failed += 1;
      console.log(`FAIL: ${name}`);
    }
  }

  finish() {
    const total = this.passed + this.failed;

    const percentage = (
      (this.passed / EXPECTED_CHECKS) *
      100
    ).toFixed(2);

    console.log("");
    console.log("=".repeat(60));
    console.log(
      "FRONTEND ENVIRONMENT SECURITY SUMMARY",
    );
    console.log("=".repeat(60));

    console.log(
      `Expected checks: ${EXPECTED_CHECKS}`,
    );

    console.log(`Executed checks: ${total}`);
    console.log(`Passed: ${this.passed}`);
    console.log(`Failed: ${this.failed}`);
    console.log(`Success rate: ${percentage}%`);

    if (
      total === EXPECTED_CHECKS &&
      this.passed === EXPECTED_CHECKS &&
      this.failed === 0
    ) {
      console.log("");
      console.log(
        "SUCCESS: FRONTEND ENVIRONMENT SECURITY VERIFICATION PASSED",
      );

      console.log(
        "CREDENTIAL VALUES: NOT DISPLAYED",
      );

      console.log(
        "PUBLIC DEPLOYMENT: NOT APPROVED",
      );

      return 0;
    }

    console.log("");
    console.log(
      "FAILED: FRONTEND ENVIRONMENT SECURITY VERIFICATION",
    );

    return 1;
  }
}

// ==================================================
// HELPER FUNCTIONS
// ==================================================

function configured(value) {
  return (
    typeof value === "string" &&
    value.trim().length > 0
  );
}

function isFile(filePath) {
  try {
    return fs.statSync(filePath).isFile();
  } catch {
    return false;
  }
}

function readEnvironment(filePath) {
  try {
    const raw = fs
      .readFileSync(filePath, "utf8")
      .replace(/^\uFEFF/, "");

    return {
      valid: true,
      raw,
      values: parseEnv(raw),
    };
  } catch {
    return {
      valid: false,
      raw: "",
      values: {},
    };
  }
}

function getDuplicateVariables(raw) {
  const counts = new Map();

  const pattern =
    /^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=/gm;

  for (const match of raw.matchAll(pattern)) {
    const name = match[1].toUpperCase();

    counts.set(
      name,
      (counts.get(name) || 0) + 1,
    );
  }

  return [...counts.entries()]
    .filter(([, count]) => count > 1)
    .map(([name]) => name);
}

function classifySupabaseKey(key) {
  if (!configured(key)) {
    return "missing";
  }

  if (
    key.startsWith("sb_publishable_") &&
    key.length > "sb_publishable_".length
  ) {
    return "publishable";
  }

  if (key.startsWith("sb_secret_")) {
    return "secret";
  }

  const parts = key.split(".");

  if (parts.length !== 3) {
    return "unknown";
  }

  try {
    const payload = JSON.parse(
      Buffer.from(
        parts[1],
        "base64url",
      ).toString("utf8"),
    );

    if (payload.role === "anon") {
      return "legacy-anon";
    }

    if (payload.role === "service_role") {
      return "legacy-service-role";
    }
  } catch {
    return "unknown";
  }

  return "unknown";
}

function normalizeUrl(value) {
  if (!configured(value)) {
    return "";
  }

  return value.trim().replace(/\/+$/, "");
}

function validSupabaseUrl(value) {
  try {
    const url = new URL(value);

    return (
      url.protocol === "https:" &&
      url.hostname.endsWith(".supabase.co") &&
      url.username === "" &&
      url.password === "" &&
      (url.port === "" || url.port === "443") &&
      url.pathname === "/" &&
      url.search === "" &&
      url.hash === ""
    );
  } catch {
    return false;
  }
}

function validApiUrl(value) {
  try {
    const url = new URL(value);

    return (
      ["http:", "https:"].includes(
        url.protocol,
      ) &&
      Boolean(url.hostname) &&
      url.username === "" &&
      url.password === "" &&
      url.search === "" &&
      url.hash === "" &&
      url.pathname.replace(/\/+$/, "") ===
        "/api/v1"
    );
  } catch {
    return false;
  }
}

function containsPlaceholder(value) {
  return (
    configured(value) &&
    PLACEHOLDER_PATTERN.test(value)
  );
}

function isPrivilegedKey(value) {
  const type = classifySupabaseKey(value);

  return (
    type === "secret" ||
    type === "legacy-service-role"
  );
}

function containsDatabaseUrl(value) {
  if (!configured(value)) {
    return false;
  }

  return /(?:postgres(?:ql)?(?:\+[\w]+)?|mysql|mongodb(?:\+srv)?):\/\//i.test(
    value,
  );
}

function containsPrivateKey(value) {
  if (!configured(value)) {
    return false;
  }

  return /-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----/.test(
    value,
  );
}

function containsSecretReference(value) {
  if (!configured(value)) {
    return false;
  }

  return /\$(?:\{[A-Za-z_][A-Za-z0-9_]*\}|[A-Za-z_][A-Za-z0-9_]*)/.test(
    value,
  );
}

function gitCommand(...args) {
  return spawnSync("git", args, {
    cwd: FRONTEND_DIR,
    encoding: "utf8",
    windowsHide: true,
    timeout: 30000,
  });
}

function isGitIgnored(fileName) {
  const result = gitCommand(
    "check-ignore",
    "--no-index",
    "--quiet",
    "--",
    fileName,
  );

  return result.status === 0;
}

function isGitUntracked(fileName) {
  const result = gitCommand(
    "ls-files",
    "--",
    fileName,
  );

  return (
    result.status === 0 &&
    (result.stdout || "").trim() === ""
  );
}

// ==================================================
// MAIN SECURITY VERIFICATION
// ==================================================

function main() {
  const audit = new SecurityAudit();

  console.log("=".repeat(60));
  console.log(
    "FRONTEND ENVIRONMENT SECURITY VERIFICATION",
  );
  console.log("=".repeat(60));

  // ==================================================
  // SECTION 1
  // ENVIRONMENT FILE INTEGRITY - 6 CHECKS
  // ==================================================

  audit.section("ENVIRONMENT FILE INTEGRITY");

  const env = readEnvironment(ENV_PATH);

  audit.check(
    "Frontend environment file exists",
    isFile(ENV_PATH),
  );

  audit.check(
    "Frontend environment template exists",
    isFile(TEMPLATE_PATH),
  );

  audit.check(
    "Frontend environment file is nonempty",
    env.raw.trim().length > 0,
  );

  audit.check(
    "Frontend environment file parsed successfully",
    env.valid,
  );

  const duplicates = getDuplicateVariables(
    env.raw,
  );

  audit.check(
    "No duplicate frontend environment variables",
    duplicates.length === 0,
  );

  audit.check(
    "No null characters in frontend environment",
    !env.raw.includes("\0"),
  );

  const values = env.values;

  // ==================================================
  // SECTION 2
  // REQUIRED PUBLIC CONFIGURATION - 5 CHECKS
  // ==================================================

  audit.section(
    "REQUIRED PUBLIC CONFIGURATION",
  );

  for (const variable of REQUIRED_VARIABLES) {
    audit.check(
      `${variable} configured`,
      configured(values[variable]),
    );
  }

  const publicNames = Object.keys(values)
    .filter((name) =>
      name.toUpperCase().startsWith(
        "NEXT_PUBLIC_",
      ),
    );

  audit.check(
    "Only approved public environment variables",
    publicNames.every((name) =>
      APPROVED_PUBLIC_VARIABLES.has(name),
    ),
  );

  audit.check(
    "No recognized public configuration placeholders",
    REQUIRED_VARIABLES.every(
      (name) =>
        !containsPlaceholder(values[name]),
    ),
  );

  // ==================================================
  // SECTION 3
  // SUPABASE CONFIGURATION - 4 CHECKS
  // ==================================================

  audit.section("SUPABASE CONFIGURATION");

  const supabaseUrl =
    values.NEXT_PUBLIC_SUPABASE_URL || "";

  const supabaseKey =
    values.NEXT_PUBLIC_SUPABASE_ANON_KEY ||
    "";

  const keyType =
    classifySupabaseKey(supabaseKey);

  audit.check(
    "Supabase HTTPS project URL is valid",
    validSupabaseUrl(supabaseUrl),
  );

  audit.check(
    "Supabase key has an approved public classification",
    PUBLIC_KEY_TYPES.has(keyType),
  );

  audit.check(
    "Supabase key is not a secret key",
    configured(supabaseKey) &&
      !supabaseKey.startsWith("sb_secret_"),
  );

  audit.check(
    "Supabase key is not a service-role key",
    configured(supabaseKey) &&
      keyType !== "legacy-service-role",
  );

  console.log(
    `Supabase key classification: ${keyType}`,
  );

  // ==================================================
  // SECTION 4
  // BACKEND API CONFIGURATION - 4 CHECKS
  // ==================================================

  audit.section("BACKEND API CONFIGURATION");

  const apiUrl =
    values.NEXT_PUBLIC_API_URL || "";

  audit.check(
    "Backend API URL is valid",
    validApiUrl(apiUrl),
  );

  audit.check(
    "Backend API URL matches local approved endpoint",
    normalizeUrl(apiUrl) ===
      "http://127.0.0.1:8000/api/v1",
  );

  let apiCredentialsAbsent = false;
  let apiQueryAbsent = false;

  try {
    const parsedApi = new URL(apiUrl);

    apiCredentialsAbsent =
      parsedApi.username === "" &&
      parsedApi.password === "";

    apiQueryAbsent =
      parsedApi.search === "" &&
      parsedApi.hash === "";
  } catch {
    // Invalid URLs fail both checks.
  }

  audit.check(
    "Backend API URL contains no embedded credentials",
    apiCredentialsAbsent,
  );

  audit.check(
    "Backend API URL contains no query or fragment",
    apiQueryAbsent,
  );

  // ==================================================
  // SECTION 5
  // SENSITIVE CONFIGURATION - 6 CHECKS
  // ==================================================

  audit.section("SENSITIVE CONFIGURATION");

  const entries = Object.entries(values);

  const sensitiveNames = entries
    .filter(([name]) =>
      SENSITIVE_NAME_PATTERN.test(name),
    )
    .map(([name]) => name);

  audit.check(
    "No prohibited sensitive variable names",
    sensitiveNames.length === 0,
  );

  audit.check(
    "No database connection URLs",
    entries.every(
      ([, value]) =>
        !containsDatabaseUrl(value),
    ),
  );

  audit.check(
    "No recognized privileged Supabase keys",
    entries.every(
      ([, value]) => !isPrivilegedKey(value),
    ),
  );

  audit.check(
    "No recognized private key material",
    entries.every(
      ([, value]) => !containsPrivateKey(value),
    ),
  );

  audit.check(
    "No variable expansion references in public values",
    publicNames.every(
      (name) =>
        !containsSecretReference(values[name]),
    ),
  );

  audit.check(
    "All configured frontend variables are approved",
    entries.every(([name]) =>
      APPROVED_PUBLIC_VARIABLES.has(name),
    ),
  );

  // ==================================================
  // SECTION 6
  // ADDITIONAL ENVIRONMENT FILES - 5 CHECKS
  // ==================================================

  audit.section(
    "ADDITIONAL ENVIRONMENT FILES",
  );

  const existingFiles =
    ENVIRONMENT_FILES.filter((fileName) =>
      isFile(
        path.join(FRONTEND_DIR, fileName),
      ),
    );

  const additionalEnvironments =
    existingFiles.map((fileName) => ({
      fileName,
      ...readEnvironment(
        path.join(FRONTEND_DIR, fileName),
      ),
    }));

  audit.check(
    "All existing environment files are readable",
    additionalEnvironments.every(
      (item) => item.valid,
    ),
  );

  audit.check(
    "No duplicate variables in environment files",
    additionalEnvironments.every(
      (item) =>
        getDuplicateVariables(item.raw)
          .length === 0,
    ),
  );

  audit.check(
    "No unapproved variables in environment files",
    additionalEnvironments.every((item) =>
      Object.keys(item.values).every(
        (name) =>
          APPROVED_PUBLIC_VARIABLES.has(name),
      ),
    ),
  );

  audit.check(
    "No recognized privileged credentials in environment files",
    additionalEnvironments.every((item) =>
      Object.values(item.values).every(
        (value) =>
          !isPrivilegedKey(value) &&
          !containsDatabaseUrl(value) &&
          !containsPrivateKey(value) &&
          !containsSecretReference(value),
      ),
    ),
  );

  audit.check(
    "No conflicting configuration across environment files",
    additionalEnvironments.every((item) =>
      Object.entries(item.values).every(
        ([name, value]) =>
          values[name] === value,
      ),
    ),
  );

  console.log(
    `Environment files inspected: ${existingFiles.length}`,
  );

  for (const fileName of existingFiles) {
    console.log(`  ${fileName}`);
  }

  // ==================================================
  // SECTION 7
  // BACKEND CONFIGURATION CONSISTENCY - 4 CHECKS
  // ==================================================

  audit.section(
    "BACKEND CONFIGURATION CONSISTENCY",
  );

  const backendEnv = readEnvironment(
    BACKEND_ENV_PATH,
  );

  audit.check(
    "Backend environment configuration is readable",
    backendEnv.valid,
  );

  audit.check(
    "Frontend and backend Supabase URLs match",
    backendEnv.valid &&
      configured(supabaseUrl) &&
      normalizeUrl(supabaseUrl) ===
        normalizeUrl(
          backendEnv.values.SUPABASE_URL,
        ),
  );

  audit.check(
    "Frontend and backend Supabase public keys match",
    backendEnv.valid &&
      configured(supabaseKey) &&
      supabaseKey ===
        backendEnv.values.SUPABASE_ANON_KEY,
  );

  const databaseUrl =
    backendEnv.values.DATABASE_URL || "";

  let databasePassword = "";

  try {
    const parsedDatabase = new URL(
      databaseUrl,
    );

    databasePassword = decodeURIComponent(
      parsedDatabase.password,
    );
  } catch {
    // A missing or unparseable credential fails
    // the following verification.
  }

  audit.check(
    "Backend database credentials absent from frontend environment files",
    backendEnv.valid &&
      configured(databaseUrl) &&
      configured(databasePassword) &&
      additionalEnvironments.every(
        (item) =>
          !item.raw.includes(databaseUrl) &&
          !item.raw.includes(
            databasePassword,
          ),
      ),
  );

  // ==================================================
  // SECTION 8
  // PROCESS ENVIRONMENT - 3 CHECKS
  // ==================================================

  audit.section("PROCESS ENVIRONMENT");

  const processPublicEntries =
    Object.entries(process.env).filter(
      ([name]) =>
        name.toUpperCase().startsWith(
          "NEXT_PUBLIC_",
        ),
    );

  audit.check(
    "No unapproved public process variables",
    processPublicEntries.every(([name]) =>
      APPROVED_PUBLIC_VARIABLES.has(name),
    ),
  );

  audit.check(
    "No conflicting public process overrides",
    processPublicEntries.every(
      ([name, value]) =>
        values[name] === value,
    ),
  );

  audit.check(
    "No recognized secrets in public process variables",
    processPublicEntries.every(
      ([name, value]) =>
        !SENSITIVE_NAME_PATTERN.test(name) &&
        !isPrivilegedKey(value) &&
        !containsDatabaseUrl(value) &&
        !containsPrivateKey(value) &&
        !containsSecretReference(value),
    ),
  );

  // ==================================================
  // SECTION 9
  // GIT PROTECTION - 3 CHECKS
  // ==================================================

  audit.section("GIT PROTECTION");

  const repository = gitCommand(
    "rev-parse",
    "--is-inside-work-tree",
  );

  audit.check(
    "Git repository is available",
    repository.status === 0 &&
      (repository.stdout || "").trim() ===
        "true",
  );

  audit.check(
    "All existing frontend environment files are ignored",
    existingFiles.length > 0 &&
      existingFiles.every(isGitIgnored),
  );

  audit.check(
    "All existing frontend environment files are untracked",
    existingFiles.length > 0 &&
      existingFiles.every(isGitUntracked),
  );

  return audit.finish();
}

// ==================================================
// ENTRY POINT
// ==================================================

try {
  process.exitCode = main();
} catch (error) {
  console.log("");
  console.log(
    "Verification terminated:",
    error instanceof Error
      ? error.name
      : "UnknownError",
  );

  console.log(
    "Exception details suppressed to protect credentials.",
  );

  process.exitCode = 1;
}