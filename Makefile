venv:
	python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'

test:
	.venv/bin/pytest --cov=esimtm

# Branch coverage per module in the terminal, and an HTML report in htmlcov/ (gitignored).
cov:
	.venv/bin/pytest --cov=esimtm --cov-branch --cov-report=term-missing --cov-report=html

# Tests that need Docker and the reference images (marked @pytest.mark.docker).
test-docker:
	.venv/bin/pytest -m docker

lint:
	.venv/bin/ruff check src tests tools eval

.PHONY: venv test cov test-docker lint
