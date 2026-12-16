param(
    [ValidateSet("start", "stop", "status", "reset", "run")]
    [string]$Action = "start"
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PgBase = Join-Path $RootDir ".local_pg"
$PgBin = Join-Path $PgBase "pgsql\bin"
$DataBase = Join-Path $PgBase "data"
$LogBase = Join-Path $PgBase "logs"
$PyExe = Join-Path $RootDir ".venv\Scripts\python.exe"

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

function Test-PgReady([int]$Port) {
    $code = "import sys, psycopg2`ntry:`n c=psycopg2.connect(host='127.0.0.1',port=$Port,dbname='postgres',user='postgres',password='postgres',connect_timeout=2)`n c.close()`nexcept Exception:`n sys.exit(1)"
    & $PyExe -c $code
    return ($LASTEXITCODE -eq 0)
}

function Ensure-DlmsDb([int]$Port, [string]$NodeName) {
    $code = @'
import sys, psycopg2
port = int(sys.argv[1])
node = sys.argv[2]
c = psycopg2.connect(host='127.0.0.1', port=port, dbname='postgres', user='postgres', password='postgres')
c.autocommit = True
with c.cursor() as cur:
    cur.execute('SELECT 1 FROM pg_database WHERE datname = %s', ('dlms',))
    if not cur.fetchone():
        cur.execute('CREATE DATABASE dlms')
        print(f'Created database dlms on {node}')
c.close()
'@
    $code | & $PyExe - $Port $NodeName
    if ($LASTEXITCODE -ne 0) { throw "Failed ensuring database 'dlms' on $NodeName (port $Port)" }
}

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

            if (-not (Test-PgReady -Port $n.Port)) {
                Write-Host "Starting $($n.Name) on 127.0.0.1:$($n.Port)..."
                Start-Process -FilePath $PgCtl -ArgumentList @("-D", "`"$dir`"", "-l", "`"$log`"", "start") -WindowStyle Hidden
                $ready = $false
                for ($i = 0; $i -lt 40; $i++) {
                    Start-Sleep -Milliseconds 500
                    if (Test-PgReady -Port $n.Port) { $ready = $true; break }
                }
                if (-not $ready) { throw "Timed out waiting for $($n.Name) on port $($n.Port). Check $log" }
            } else {
                Write-Host "$($n.Name) is already running on 127.0.0.1:$($n.Port)."
            }

            Ensure-DlmsDb -Port $n.Port -NodeName $n.Name
        }
    } finally {
        Remove-Item -Force -ErrorAction SilentlyContinue $pwFile
    }
    Write-Host "All 4 local PostgreSQL 16 nodes are online (ports 5430-5433)."
}

switch ($Action) {
    "start" {
        Start-AllNodes
    }
    "run" {
        Start-AllNodes
        Write-Host "Keeping local PostgreSQL cluster daemon alive..."
        while ($true) { Start-Sleep -Seconds 30 }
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
            $ok = Test-PgReady -Port $n.Port
            $state = if ($ok) { "ONLINE" } else { "OFFLINE" }
            Write-Host ("{0,-8} 127.0.0.1:{1} -> {2}" -f $n.Name, $n.Port, $state)
        }
    }
}
