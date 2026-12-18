PYTHON ?= python3
CONFIG ?= configs/build.yaml
SAMPLE_OUT ?= build/sample

.PHONY: test sample fingerprint build lint

test:
	PYTHONPATH=src $(PYTHON) -m pytest -q tests

sample:
	PYTHON=$(PYTHON) bash scripts/run_sample.sh $(SAMPLE_OUT)

fingerprint: sample
	$(PYTHON) scripts/fingerprint.py $(SAMPLE_OUT) samples/FINGERPRINT

build:
	@test -n "$(OUT)" || { echo "usage: make build OUT=/path/to/output [CONFIG=my_build.yaml]"; exit 2; }
	bash hpc/costruisci/costruisci.sh --out $(OUT) --config $(CONFIG) --set fasi.lettura=1

lint:
	ruff format --check .
	ruff check .
