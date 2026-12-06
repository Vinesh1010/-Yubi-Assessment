IMAGE ?= yubi-bond-engine

.PHONY: run eval serve test docker-test local
## One command: build the container, price the sample set, benchmark, then serve the UI on :8000
run:
	docker build -t $(IMAGE) .
	docker run --rm -p 8000:8000 $(IMAGE)

## Same thing without Docker (Python 3.11-3.13, stdlib only)
local: eval
	PYTHONPATH=src python3 -m yubi_bond serve --port 8000

eval:
	PYTHONPATH=src python3 -m yubi_bond evaluate

serve:
	PYTHONPATH=src python3 -m yubi_bond serve --port 8000

test:
	pip install -r requirements.lock && python3 -m pytest -q

docker-test:
	docker build --build-arg WITH_TESTS=1 -t $(IMAGE)-test . && docker run --rm $(IMAGE)-test python -m pytest -q
