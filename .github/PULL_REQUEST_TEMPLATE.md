## Summary

<!-- Describe what changed and why. -->

## Related Issue

<!-- Fixes #... -->

## Test Results

- [ ] `pytest -q` passed locally
- [ ] `python scripts/sync_resources.py --check` passed
- [ ] Added or updated regression tests for the change

## Safety, Privacy & Compatibility Checklist

- [ ] **New dependencies:** Does this PR introduce any new runtime dependency? (Yes / No — explain if Yes)
- [ ] **External uploads / network:** Does this PR send user images or data over the network? (Yes / No — confirm explicit opt-in gating if Yes)
- [ ] **System settings:** Does this PR touch OS cursor settings, registry, or install scripts? (Yes / No — confirm strict confirmation & rollback tests if Yes)
- [ ] **Existing projects:** Does this PR preserve backward compatibility for existing `projects/*/project.json` manifests?
- [ ] **Localization & docs:** Updated both `zh-CN.json` and `en-US.json` (if UI changed) and relevant docs (`README.md` / `README.zh-CN.md` / `docs/`).
- [ ] **Privacy hygiene:** Confirmed zero API keys, `.env`, local absolute paths, or third-party copyrighted art included.
