$ErrorActionPreference = "Stop"

$profiles = @(
  @{ Users = 100; SpawnRate = 10; Duration = "5m"; Name = "100-users" },
  @{ Users = 500; SpawnRate = 50; Duration = "10m"; Name = "500-users" },
  @{ Users = 1000; SpawnRate = 100; Duration = "15m"; Name = "1000-users" }
)

New-Item -ItemType Directory -Force -Path ".\load_tests\reports" | Out-Null

foreach ($profile in $profiles) {
  locust `
    --headless `
    --host http://localhost:8000 `
    --users $profile.Users `
    --spawn-rate $profile.SpawnRate `
    --run-time $profile.Duration `
    --csv ".\load_tests\reports\$($profile.Name)" `
    --html ".\load_tests\reports\$($profile.Name).html" `
    -f ".\load_tests\locustfile.py"
}

