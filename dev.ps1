# Starts the project database (port 5433), the backend and the frontend.
# Uses ports 8000 and 3000, or the next free ones when another program has them.
$root = $PSScriptRoot
$bin = "C:\Program Files\PostgreSQL\17\bin"
$data = Join-Path $root ".local\pgdata"
if (-not (Test-Path $data)) {
    & "$bin\initdb.exe" -D $data -U tarnfield -A trust -E UTF8 --locale=C | Out-Null
}
& "$bin\pg_isready.exe" -h 127.0.0.1 -p 5433 | Out-Null
if ($LASTEXITCODE -ne 0) {
    $quoted = '"' + $data + '"'
    $log = '"' + (Join-Path $root ".local\pg.log") + '"'
    Start-Process "$bin\pg_ctl.exe" -ArgumentList "-D $quoted -o `"-p 5433 -c listen_addresses=127.0.0.1`" -l $log -w start" -WindowStyle Hidden
    # Not -Wait: that would also wait for the database server itself.
    foreach ($i in 1..30) {
        & "$bin\pg_isready.exe" -h 127.0.0.1 -p 5433 | Out-Null
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 1
    }
}
$names = & "$bin\psql.exe" -h 127.0.0.1 -p 5433 -U tarnfield -d postgres -Atc "select datname from pg_database"
foreach ($db in "tarnfield", "tarnfield_test") {
    if ($names -notcontains $db) { & "$bin\createdb.exe" -h 127.0.0.1 -p 5433 -U tarnfield $db }
}
Push-Location "$root\backend"
& .venv\Scripts\alembic.exe upgrade head
& .venv\Scripts\python.exe -m scripts.seed
Pop-Location
function Get-FreePort([int]$Port) {
    while (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) { $Port++ }
    $Port
}
$api = Get-FreePort 8000
$web = Get-FreePort 3000
Start-Process powershell -WorkingDirectory "$root\backend" -ArgumentList "-NoExit", "-Command", ".venv\Scripts\uvicorn.exe app.main:app --port $api"
Start-Process powershell -WorkingDirectory "$root\frontend" -ArgumentList "-NoExit", "-Command", "`$env:BACKEND_URL='http://127.0.0.1:$api'; npm run dev -- -p $web"
Write-Host "Open http://localhost:$web"
