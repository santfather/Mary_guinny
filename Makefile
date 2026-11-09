# Mary Studio — CPU-only verification. No GPU/ComfyUI/DB migrations.
.PHONY: verify backend-test root-test ui-test typecheck compile

verify: compile backend-test root-test ui-test typecheck

compile:
	python3 -m compileall -q backend/app worker pipeline tests backend/tests

backend-test:
	cd backend && .venv/bin/python -m pytest -q

root-test:
	.venv/bin/python -m pytest tests -q

ui-test:
	cd ui && npm test

typecheck:
	cd ui && npx tsc --noEmit
