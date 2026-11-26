# Convenience targets (Windows users: use `python tasks.py <setup|test|lint|ci>` instead; it does the same)
PY ?= python

.PHONY: setup test lint ci report dashboard space

setup:
	$(PY) -m pip install -e ".[dev,ui]"

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check src tests tasks.py

ci: lint test

report:
	$(PY) -m jobskill.cli build-report

dashboard:
	streamlit run src/jobskill/dashboard/app.py

space:
	$(PY) -m jobskill.cli build-space
