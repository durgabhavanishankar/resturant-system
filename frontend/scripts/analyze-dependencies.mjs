
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const CURRENT_FILE = fileURLToPath(import.meta.url);

const BASE_DIR = path.resolve(
  path.dirname(CURRENT_FILE),
  ".."
);

const REPORT_DIR = path.join(
  BASE_DIR,
  "audit-reports"
);

const REPORTS = [
  {
    label: "Complete frontend dependencies",
    filename: "full-dependency-audit.json",
  },
  {
    label: "Production frontend dependencies",
    filename: "production-dependency-audit.json",
  },
];

const SEVERITIES = [
  "info",
  "low",
  "moderate",
  "high",
  "critical",
];

function printDivider() {
  console.log("=".repeat(80));
}

function readReport(filename) {
  const reportPath = path.join(
    REPORT_DIR,
    filename
  );

  if (!fs.existsSync(reportPath)) {
    throw new Error(
      `Audit report not found: ${filename}`
    );
  }

  const content = fs
    .readFileSync(reportPath, "utf8")
    .replace(/^\uFEFF/, "");

  return JSON.parse(content);
}

function analyzeReport(label, filename) {
  console.log("");
  printDivider();
  console.log(label.toUpperCase());
  printDivider();

  let report;

  try {
    report = readReport(filename);
  } catch (error) {
    console.log(`ERROR: ${error.message}`);
    return false;
  }

  if (report.error) {
    console.log("ERROR: Audit execution failed.");

    console.log(
      JSON.stringify(report.error, null, 2)
    );

    return false;
  }

  const metadata = report.metadata;
  const summary = metadata?.vulnerabilities;

  if (
    !summary ||
    !Number.isInteger(summary.total) ||
    summary.total < 0 ||
    !report.vulnerabilities ||
    typeof report.vulnerabilities !== "object"
  ) {
    console.log(
      "ERROR: Invalid or incomplete audit report."
    );

    return false;
  }

  for (const severity of SEVERITIES) {
    if (
      !Number.isInteger(summary[severity]) ||
      summary[severity] < 0
    ) {
      console.log(
        `ERROR: Invalid ${severity} count.`
      );

      return false;
    }
  }

  const calculatedTotal = SEVERITIES.reduce(
    (total, severity) =>
      total + summary[severity],
    0
  );

  const vulnerabilities = Object.entries(
    report.vulnerabilities
  );

  if (
    calculatedTotal !== summary.total ||
    vulnerabilities.length !== summary.total
  ) {
    console.log(
      "ERROR: Inconsistent vulnerability totals."
    );

    return false;
  }

  console.log(
    `Total dependencies: ${
      metadata.dependencies?.total ?? "Unknown"
    }`
  );

  console.log("");
  console.log("VULNERABILITY SUMMARY");
  console.log("-".repeat(80));

  for (const severity of SEVERITIES) {
    console.log(
      `${severity.padEnd(15)} ${summary[severity]}`
    );
  }

  console.log("-".repeat(80));

  console.log(
    `Total vulnerabilities: ${summary.total}`
  );

  if (vulnerabilities.length > 0) {
    console.log("");
    console.log("VULNERABILITY DETAILS");
    console.log("-".repeat(80));

    for (const [name, details] of vulnerabilities) {
      console.log("");
      console.log(`Package: ${name}`);

      console.log(
        `Severity: ${details.severity}`
      );

      console.log(
        `Direct dependency: ${
          details.isDirect ? "Yes" : "No"
        }`
      );

      console.log(
        `Affected range: ${
          details.range ?? "Unknown"
        }`
      );

      const fix = details.fixAvailable;

      if (fix === true) {
        console.log("Fix available: Yes");
      } else if (
        fix &&
        typeof fix === "object"
      ) {
        console.log(
          `Fix package: ${fix.name}`
        );

        console.log(
          `Fix version: ${fix.version}`
        );

        console.log(
          `Major version change: ${
            fix.isSemVerMajor ? "Yes" : "No"
          }`
        );
      } else {
        console.log(
          "Fix available: Not reported"
        );
      }

      for (const advisory of details.via ?? []) {
        if (typeof advisory === "string") {
          console.log(
            `Affected through: ${advisory}`
          );

          continue;
        }

        console.log(
          `Advisory: ${advisory.title ?? "Unknown"}`
        );

        if (advisory.url) {
          console.log(
            `Reference: ${advisory.url}`
          );
        }
      }
    }
  }

  if (summary.total > 0) {
    console.log("");
    console.log("STATUS: REVIEW REQUIRED");

    return false;
  }

  console.log("");
  console.log("STATUS: PASS");

  return true;
}

function main() {
  printDivider();

  console.log(
    "RESTAURANT SYSTEM - FRONTEND SECURITY AUDIT"
  );

  printDivider();

  const results = REPORTS.map((report) => ({
    label: report.label,
    passed: analyzeReport(
      report.label,
      report.filename
    ),
  }));

  console.log("");
  printDivider();
  console.log("FINAL AUDIT SUMMARY");
  printDivider();

  for (const result of results) {
    const status = result.passed
      ? "PASS"
      : "REVIEW REQUIRED";

    console.log(
      `${result.label.padEnd(40)} ${status}`
    );
  }

  if (results.every((result) => result.passed)) {
    console.log("");
    console.log(
      "SUCCESS: All frontend audit reports passed."
    );

    process.exitCode = 0;
  } else {
    console.log("");
    console.log(
      "PENDING: Frontend dependency review required."
    );

    process.exitCode = 1;
  }
}

main();
