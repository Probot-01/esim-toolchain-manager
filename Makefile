venv:
	python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'

test:
	.venv/bin/pytest --cov=esimtm

lint:
	.venv/bin/ruff check src tests tools eval

.PHONY: venv test lint
