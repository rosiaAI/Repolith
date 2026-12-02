.PHONY: dev test demo-zip

dev:
	docker compose -f compose.dev.yaml up --build

test:
	uv run --project backend --locked python -m pytest backend/tests --basetemp=backend/.pytest-tmp

demo-zip:
	uv run --python 3.12 python fixtures/build_demo_zip.py
