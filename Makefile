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

# Gate 3: real probes in the reference containers (and eval faults) vs
# tests/data/gate3_expected.json; writes eval/gate3/results.md.
gate3:
	.venv/bin/python eval/gate3.py

# The real CLI in the reference containers; text output saved to docs/demo/.
demo:
	.venv/bin/python eval/demo.py

# Gate 7: the use-emulating checks on H0, H1 and every eval fault; eval/gate7/results.md.
gate7:
	.venv/bin/python eval/gate7.py

# A prepared container for the demo video (dev-notes/video-script.md).
video-demo:
	bash eval/video_demo.sh

# The same command as the ubuntu job in .github/workflows/ci.yml.
lint:
	.venv/bin/ruff check src tests tools eval

# The ubuntu CI job's two steps, as ci.yml runs them. Run before every push.
ci:
	.venv/bin/python -m pytest -q
	.venv/bin/ruff check src tests tools eval

# The ubuntu CI job in clean python:3.11 and 3.12 containers, on the files git
# would commit (tracked and new, not ignored): catches what only this machine has.
ci-clean:
	bash tools/ci_clean.sh

# docs/design.md as a formal black-and-white A4 PDF, docs/design.pdf (Docker:
# pandoc/extra and minlag/mermaid-cli). Optional: make pdf DATE="23 November 2026"
pdf:
	bash tools/build_design_pdf.sh $(if $(DATE),"$(DATE)")

.PHONY: venv test cov test-docker gate3 gate7 demo video-demo lint ci ci-clean pdf
