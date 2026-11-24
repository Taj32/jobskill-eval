# Thin wrappers; the real logic is in tasks.py so Windows users can skip make entirely.
.PHONY: setup test lint format ci report
setup:
	python tasks.py setup
test:
	python tasks.py test
lint:
	python tasks.py lint
format:
	python tasks.py format
ci:
	python tasks.py ci
report:
	python tasks.py report
