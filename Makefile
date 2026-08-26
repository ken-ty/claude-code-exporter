.PHONY: test lint run once clean

test:
	python3 -m unittest discover -v

lint:
	ruff check .

run:
	python3 claude_code_exporter.py --port 9102

once:
	python3 claude_code_exporter.py --once

clean:
	rm -rf __pycache__ .ruff_cache
