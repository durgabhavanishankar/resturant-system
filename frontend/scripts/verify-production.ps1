
$ErrorActionPreference = "Stop"

Set-Location (Join-Path $PSScriptRoot "..")

$results = [System.Collections.Generic.List[object]]::new()

function Add-Result {
    param(
        [string]$Name,
        [bool]$Passed
    )

    $status = if ($Passed) { "PASS" } else { "FAIL" }

    $results.Add([PSCustomObject]@{
        Check = $Name
        Status = $status
    })

    $color = if ($Passed) { "Green" } else { "Red" }

    Write-Host "${status}: $Name" -ForegroundColor $color
}

function Test-Command {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name,

        [Parameter(Mandatory = $true)]
        [scriptblock]$Command
    )

    Write-Host ""
    Write-Host "Running: $Name" -ForegroundColor Cyan

    try {
        $global:LASTEXITCODE = -1

        . $Command

        $exitCode = $global:LASTEXITCODE

        Write-Host "Exit code: $exitCode"

        Add-Result $Name ($exitCode -eq 0)
    }
    catch {
        Write-Host "Execution error: $($_.Exception.Message)" `
            -ForegroundColor Red

        Add-Result $Name $false
    }
}

function Test-Endpoint {
    param(
        [string]$Name,
        [string]$Url,
        [int]$ExpectedStatus,
        [string]$ExpectedBodyStatus = ""
    )

    try {
        $response = Invoke-WebRequest `
            -Uri $Url `
            -UseBasicParsing `
            -TimeoutSec 15

        $valid = [int]$response.StatusCode -eq $ExpectedStatus

        if ($ExpectedBodyStatus -ne "") {
            $body = $response.Content | ConvertFrom-Json

            $valid = $valid -and (
                $body.status -eq $ExpectedBodyStatus
            )
        }

        Add-Result $Name $valid
    }
    catch {
        $valid = $false

        if ($_.Exception.Response -and
            $ExpectedStatus -ge 400 -and
            $ExpectedBodyStatus -eq "") {

            $status = [int]$_.Exception.Response.StatusCode

            $valid = $status -eq $ExpectedStatus
        }

        Add-Result $Name $valid
    }
}

Write-Host "================================================"
Write-Host "RESTAURANT SYSTEM - FINAL PRODUCTION VERIFICATION"
Write-Host "================================================"

# Production artifacts and configuration

Test-Command "Production build verification" {
    node scripts/verify-build.mjs
}

Test-Command "Environment verification" {
    node scripts/verify-environment.mjs
}

Test-Command "Dependency report analysis" {
    node scripts/analyze-dependencies.mjs
}

# Code quality

Test-Command "Build verifier syntax" {
    node --check scripts/verify-build.mjs
}

Test-Command "Environment verifier syntax" {
    node --check scripts/verify-environment.mjs
}

Test-Command "Dependency analyzer syntax" {
    node --check scripts/analyze-dependencies.mjs
}

Test-Command "TypeScript validation" {
    npx tsc --noEmit
}

Test-Command "ESLint validation" {
    npx eslint src scripts next.config.ts --max-warnings 0
}

# Dependency security

Test-Command "Full dependency audit" {
    npm audit
}

Test-Command "Production dependency audit" {
    npm audit --omit=dev
}

# Report verification

$requiredReports = @(
    "build-verification.txt",
    "environment-verification.txt",
    "build-dependencies.json",
    "next-version.txt",
    "build-id.txt",
    "runtime-versions.txt",
    "package-lock-integrity.txt",
    "code-quality-report.txt",
    "git-protection-report.txt"
)

foreach ($report in $requiredReports) {
    $reportPath = Join-Path "build-reports" $report

    $valid = (Test-Path $reportPath -PathType Leaf) -and
        ((Get-Item $reportPath).Length -gt 0)

    Add-Result "Report: $report" $valid
}

# Previous report results

$reportChecks = @{
    "code-quality-report.txt" = "Checks passed: 9/9"
    "git-protection-report.txt" = "Checks passed: 18/18"
}

foreach ($report in $reportChecks.Keys) {
    $reportPath = Join-Path "build-reports" $report

    $valid = (Test-Path $reportPath -PathType Leaf) -and
        (Select-String `
            -Path $reportPath `
            -Pattern $reportChecks[$report] `
            -SimpleMatch `
            -Quiet)

    Add-Result "Successful result: $report" $valid
}

# Confirm build ID matches the saved report

$currentBuildId = ".next\BUILD_ID"
$reportedBuildId = "build-reports\build-id.txt"

$validBuildId = $false

if ((Test-Path $currentBuildId -PathType Leaf) -and
    (Test-Path $reportedBuildId -PathType Leaf)) {

    $current = (Get-Content $currentBuildId -Raw).Trim()
    $reported = (Get-Content $reportedBuildId -Raw).Trim()

    $validBuildId = ($current.Length -gt 0) -and
        ($current -eq $reported)
}

Add-Result "Production build ID consistency" $validBuildId

# Confirm package lock integrity

$validLock = $false
$lockReport = "build-reports\package-lock-integrity.txt"

if ((Test-Path "package-lock.json" -PathType Leaf) -and
    (Test-Path $lockReport -PathType Leaf)) {

    $currentHash = (
        Get-FileHash package-lock.json -Algorithm SHA256
    ).Hash

    $validLock = Select-String `
        -Path $lockReport `
        -Pattern $currentHash `
        -SimpleMatch `
        -Quiet
}

Add-Result "Package lock integrity" $validLock

# Backend connectivity

Test-Endpoint `
    "Backend root endpoint" `
    "http://127.0.0.1:8000/" `
    200

Test-Endpoint `
    "Backend health endpoint" `
    "http://127.0.0.1:8000/api/v1/health" `
    200 `
    "healthy"

Test-Endpoint `
    "Database health endpoint" `
    "http://127.0.0.1:8000/api/v1/health/database" `
    200 `
    "connected"

Test-Endpoint `
    "Unauthenticated access blocked" `
    "http://127.0.0.1:8000/api/v1/auth/me" `
    401

Test-Endpoint `
    "Backend API documentation" `
    "http://127.0.0.1:8000/docs" `
    200

# Final summary

$total = $results.Count

$passed = @(
    $results | Where-Object { $_.Status -eq "PASS" }
).Count

$failed = $total - $passed

$summary = @(
    "RESTAURANT SYSTEM - FINAL PRODUCTION BUILD REPORT"
    "Generated: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
    "================================================"
)

foreach ($result in $results) {
    $summary += "$($result.Status): $($result.Check)"
}

$summary += @(
    "================================================"
    "Total checks: $total"
    "Passed checks: $passed"
    "Failed checks: $failed"
    "Checks passed: $passed/$total"
)

if ($failed -eq 0) {
    $summary += "SUCCESS: Final production build checks passed."
}
else {
    $summary += "FAIL: Production build requires review."
}

New-Item -ItemType Directory -Force -Path build-reports |
    Out-Null

$summary | Set-Content `
    -Encoding utf8 `
    build-reports\final-production-report.txt

$summary | ForEach-Object {
    Write-Host $_
}

if ($failed -eq 0) {
    exit 0
}
else {
    exit 1
}
