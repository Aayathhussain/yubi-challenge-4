.PHONY: run test local verify demo
run:
	docker build -t yubi-voiceaudit . && docker run --rm yubi-voiceaudit
test:
	PYTHONPATH=src python -m pytest -q
local:
	PYTHONPATH=src python -m voiceaudit.evaluate
verify: test
	python tools_mutation_check.py
demo:
	PYTHONPATH=src python -m voiceaudit.serve
