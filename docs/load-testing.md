# Load Testing

Locust scenarios live in `load_tests/locustfile.py`.

Run profiles:

```powershell
cd medifast-pulse
.\load_tests\run_profiles.ps1
```

Profiles:

- 100 users for 5 minutes.
- 500 users for 10 minutes.
- 1000 users for 15 minutes.

Measured outputs:

- Latency percentiles.
- Throughput.
- Error rates.
- Endpoint-level request counts.

