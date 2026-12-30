
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const BASE_DIR = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  ".."
);

const BUILD_DIR = path.join(BASE_DIR, ".next");

// Verify that a file exists.
function fileExists(filePath) {
  try {
    return fs.statSync(filePath).isFile();
  } catch {
    return false;
  }
}

// Verify that a directory exists.
function directoryExists(directoryPath) {
  try {
    return fs.statSync(directoryPath).isDirectory();
  } catch {
    return false;
  }
}

// Verify that a JSON file contains valid JSON.
function validJson(filePath) {
  try {
    const content = fs
      .readFileSync(filePath, "utf8")
      .replace(/^\uFEFF/, "");

    const parsed = JSON.parse(content);

    return (
      parsed !== null &&
      typeof parsed === "object" &&
      !Array.isArray(parsed)
    );
  } catch {
    return false;
  }
}

// Verify that the production build identifier is valid.
function validBuildId() {
  try {
    const buildId = fs
      .readFileSync(
        path.join(BUILD_DIR, "BUILD_ID"),
        "utf8"
      )
      .trim();

    return buildId.length > 0;
  } catch {
    return false;
  }
}

// Calculate the total size of a directory.
function getDirectorySize(directoryPath) {
  let total = 0;

  const entries = fs.readdirSync(directoryPath, {
    withFileTypes: true,
  });

  for (const entry of entries) {
    const entryPath = path.join(
      directoryPath,
      entry.name
    );

    if (entry.isDirectory()) {
      total += getDirectorySize(entryPath);
    } else if (entry.isFile()) {
      total += fs.statSync(entryPath).size;
    }
  }

  return total;
}

// Convert bytes to megabytes.
function formatSize(bytes) {
  return (bytes / (1024 * 1024)).toFixed(2);
}

// Main production build verification.
function main() {
  console.log("=".repeat(75));

  console.log(
    "RESTAURANT SYSTEM - PRODUCTION BUILD VERIFICATION"
  );

  console.log("=".repeat(75));

  const checks = [
    {
      label: "Production build directory exists",
      passed: directoryExists(BUILD_DIR),
    },
    {
      label: "Production build identifier exists",
      passed: fileExists(
        path.join(BUILD_DIR, "BUILD_ID")
      ),
    },
    {
      label: "Production build identifier valid",
      passed: validBuildId(),
    },
    {
      label: "Server build directory exists",
      passed: directoryExists(
        path.join(BUILD_DIR, "server")
      ),
    },
    {
      label: "Static assets directory exists",
      passed: directoryExists(
        path.join(BUILD_DIR, "static")
      ),
    },
    {
      label: "Build manifest valid",
      passed: validJson(
        path.join(BUILD_DIR, "build-manifest.json")
      ),
    },
    {
      label: "Routes manifest valid",
      passed: validJson(
        path.join(BUILD_DIR, "routes-manifest.json")
      ),
    },
    {
      label: "Prerender manifest valid",
      passed: validJson(
        path.join(
          BUILD_DIR,
          "prerender-manifest.json"
        )
      ),
    },
    {
      label: "Package configuration valid",
      passed: validJson(
        path.join(BASE_DIR, "package.json")
      ),
    },
    {
      label: "Package lock configuration valid",
      passed: validJson(
        path.join(BASE_DIR, "package-lock.json")
      ),
    },
  ];

  for (const check of checks) {
    console.log(
      `${check.label.padEnd(55)} ${
        check.passed ? "PASS" : "FAIL"
      }`
    );
  }

  console.log("-".repeat(75));
  console.log("BUILD INFORMATION");
  console.log("-".repeat(75));

  if (validBuildId()) {
    const buildId = fs
      .readFileSync(
        path.join(BUILD_DIR, "BUILD_ID"),
        "utf8"
      )
      .trim();

    console.log(`Build ID: ${buildId}`);
  }

  if (directoryExists(BUILD_DIR)) {
    try {
      const totalSize = getDirectorySize(BUILD_DIR);

      console.log(
        `Total build size: ${formatSize(totalSize)} MB`
      );

      const serverPath = path.join(
        BUILD_DIR,
        "server"
      );

      if (directoryExists(serverPath)) {
        console.log(
          `Server bundle directory: ${
            formatSize(getDirectorySize(serverPath))
          } MB`
        );
      }

      const staticPath = path.join(
        BUILD_DIR,
        "static"
      );

      if (directoryExists(staticPath)) {
        console.log(
          `Static assets directory: ${
            formatSize(getDirectorySize(staticPath))
          } MB`
        );
      }
    } catch {
      console.log("Build size information unavailable.");
    }
  }

  console.log("-".repeat(75));

  const passedCount = checks.filter(
    (check) => check.passed
  ).length;

  const failedCount = checks.length - passedCount;

  console.log(`Total checks: ${checks.length}`);
  console.log(`Passed checks: ${passedCount}`);
  console.log(`Failed checks: ${failedCount}`);

  console.log(
    `Checks passed: ${passedCount}/${checks.length}`
  );

  console.log("=".repeat(75));

  if (checks.every((check) => check.passed)) {
    console.log(
      "SUCCESS: Production build verification passed."
    );

    process.exitCode = 0;
  } else {
    console.log(
      "FAIL: Production build requires review."
    );

    process.exitCode = 1;
  }

  console.log("=".repeat(75));
}

main();
