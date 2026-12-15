# Verification

Run the Windows offline tests from the repository root using the dependencies in requirements-test.txt.

```powershell
python -X utf8 -m unittest discover -s tests -v
python -X utf8 gui_selftest.py
```

The tests use simulated contacts and device connections. The packaged checks exercise startup, shutdown and profile cleanup when the local build is available. Verify hardware delivery separately with consenting participants.
