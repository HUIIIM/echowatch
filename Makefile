# Developer shortcuts. Everything here is also documented in CONTRIBUTING.md.
.PHONY: install lint format test check serve docker clean

install:  ## editable install with every extra used in development
	pip install -e ".[dev,web,mcp]"

lint:
	ruff check .
	mypy src

format:
	ruff check --fix .

test:
	python -m pytest -q

check: lint test

serve:
	echowatch serve

docker:
	docker build -t echowatch:dev .

clean:
	rm -rf build dist *.egg-info src/*.egg-info .pytest_cache .ruff_cache
	find . -name __pycache__ -prune -exec rm -rf {} +
