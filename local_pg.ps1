param(
    [ValidateSet("start", "stop", "status", "reset")]
    [string]$Action = "start"
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PgBase = Join-Path $RootDir ".local_pg"
$PgBin = Join-Path $PgBase "pgsql\bin"
$DataBase = Join-Path $PgBase "data"
$LogBase = Join-Path $PgBase "logs"

$Nodes = @(
    @{ Name = "hq_db";  Port = 5430 },
    @{ Name = "khi_db"; Port = 5431 },
    @{ Name = "lhr_db"; Port = 5432 },
    @{ Name = "isb_db"; Port = 5433 }
)

if (-not (Test-Path (Join-Path $PgBin "pg_ctl.exe"))) {
    Write-Error "Portable PostgreSQL 16 binaries not found at $PgBin"
    exit 1
}

New-Item -ItemType Directory -Force -Path $DataBase, $LogBase | Out-Null

$PgCtl = Join-Path $PgBin "pg_ctl.exe"
$InitDb = Join-Path $PgBin "initdb.exe"
$PgIsReady = Join-Path $PgBin "pg_isready.exe"
$Psql = Join-Path $PgBin "psql.exe"

function Stop-AllNodes {
    foreach ($n in $Nodes) {
        $dir = Join-Path $DataBase $n.Name
        if (Test-Path (Join-Path $dir "postmaster.pid")) {
            Write-Host "Stopping $($n.Name) (port $($n.Port))..."
            & $PgCtl -D $dir -m fast stop | Out-Null
        }
    }
}

function Start-AllNodes {
    $pwFile = Join-Path $PgBase "pgpass.tmp"
    [System.IO.File]::WriteAllText($pwFile, "postgres")
    try {
        foreach ($n in $Nodes) {
            $dir = Join-Path $DataBase $n.Name
            $log = Join-Path $LogBase "$($n.Name).log"

            if (-not (Test-Path (Join-Path $dir "PG_VERSION"))) {
                Write-Host "Initializing $($n.Name) data directory at $dir..."
                & $InitDb -D $dir -U postgres -E UTF8 --auth=scram-sha-256 --pwfile=$pwFile | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "initdb failed for $($n.Name)" }

                $conf = @"

# DLMS Distributed PostgreSQL 16 Configuration
listen_addresses = '127.0.0.1'
port = $($n.Port)
wal_level = logical
max_prepared_transactions = 20
max_connections = 100
max_replication_slots = 10
max_wal_senders = 10
"@
                Add-Content -Path (Join-Path $dir "postgresql.conf") -Value $conf -Encoding ASCII
            }

            & $PgCtl -D $dir status *> $null
            if ($LASTEXITCODE -ne 0) {
                Write-Host "Starting $($n.Name) on 127.0.0.1:$($n.Port)..."
                & $PgCtl -D $dir -l $log -w start | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "pg_ctl start failed for $($n.Name). Check $log" }
            } else {
                Write-Host "$($n.Name) is already running on 127.0.0.1:$($n.Port)."
            }

            # Ensure database 'dlms' exists
            $env:PGPASSWORD = "postgres"
            $exists = & $Psql -h 127.0.0.1 -p $n.Port -U postgres -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = 'dlms'"
            if ($exists.Trim() -ne "1") {
                Write-Host "Creating database 'dlms' on $($n.Name)..."
                & $Psql -h 127.0.0.1 -p $n.Port -U postgres -d postgres -c "CREATE DATABASE dlms;" | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "CREATE DATABASE dlms failed on $($n.Name)" }
            }
        }
    } finally {
        Remove-Item -Force -ErrorAction SilentlyContinue $pwFile
        Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    }
    Write-Host "All 4 local PostgreSQL 16 nodes are online (ports 5430-5433)."
}

switch ($Action) {
    "start" {
        Start-AllNodes
    }
    "stop" {
        Stop-AllNodes
        Write-Host "All 4 local PostgreSQL 16 nodes stopped."
    }
    "reset" {
        Stop-AllNodes
        if (Test-Path $DataBase) {
            Remove-Item -Recurse -Force $DataBase
        }
        Start-AllNodes
    }
    "status" {
        foreach ($n in $Nodes) {
            $dir = Join-Path $DataBase $n.Name
            & $PgIsReady -h 127.0.0.1 -p $n.Port -U postgres -d dlms
        }
    }
}
