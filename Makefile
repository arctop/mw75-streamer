.DEFAULT_GOAL := help
.PHONY: help install install-dev install-docs install-hooks lint format type-check test coverage check \
	build docs docs-serve docs-clean clean version-patch version-minor version-major

UV ?= uv

help: ## Show the available targets
	@echo "MW75 EEG Streamer - available targets:"
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  %-14s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# Environment -----------------------------------------------------------------

install: ## Sync the dev environment from uv.lock (all extras + dev tools)
	$(UV) sync --all-extras

install-dev: install ## Alias for install

install-docs: ## Sync the environment including the docs toolchain
	$(UV) sync --all-extras --group docs

install-hooks: ## Install the git pre-commit hook (runs lint and type checks)
	@git rev-parse --git-dir > /dev/null 2>&1 || { echo "Error: not in a git repository"; exit 1; }
	cp hooks/pre-commit "$$(git rev-parse --git-path hooks)/pre-commit"
	chmod +x "$$(git rev-parse --git-path hooks)/pre-commit"
	@echo "Pre-commit hook installed: 'make lint type-check' now runs before each commit."

# Quality ---------------------------------------------------------------------

lint: ## Check formatting and lint rules (changes nothing)
	$(UV) run ruff format --check .
	$(UV) run ruff check .

format: ## Format the code and apply safe lint fixes
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

type-check: ## Run mypy for the native platform and for Windows
	$(UV) run mypy
	$(UV) run mypy --platform win32

test: ## Run the unit tests (no hardware needed)
	$(UV) run pytest
	@echo "Hardware-free end-to-end check: uv run mw75-streamer --mock --browser"

coverage: ## Run the unit tests with a coverage report
	$(UV) run pytest --cov --cov-report=term-missing

check: lint type-check test ## Run everything CI runs

# Packaging and docs ----------------------------------------------------------

build: ## Build the sdist and wheel into dist/
	rm -rf dist
	$(UV) build

docs: ## Build the Sphinx docs into docs/api/
	$(UV) run --group docs sphinx-build -b html docs-src docs/api
	@echo "Documentation built in docs/api/"

docs-serve: docs ## Build the docs and serve them on http://localhost:8000/api/
	cd docs && $(UV) run python -m http.server 8000

docs-clean: ## Remove built documentation
	rm -rf docs-src/_build docs/api

clean: ## Remove build artifacts and caches
	rm -rf build dist *.egg-info docs-src/_build .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov
	find . -type d -name __pycache__ -not -path "./.venv/*" -prune -exec rm -rf {} +

# Versioning (pyproject.toml is the single source of truth) -------------------

version-patch: ## Bump the patch version (1.1.0 -> 1.1.1)
	$(UV) version --bump patch

version-minor: ## Bump the minor version (1.1.0 -> 1.2.0)
	$(UV) version --bump minor

version-major: ## Bump the major version (1.1.0 -> 2.0.0)
	$(UV) version --bump major
