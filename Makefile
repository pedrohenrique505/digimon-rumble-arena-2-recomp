PYTHON ?= $(if $(wildcard .cache/venv/bin/python),.cache/venv/bin/python,python3)

.PHONY: check inputs drift isa oracle

check: inputs drift isa

inputs:
	$(PYTHON) tools/audit/check_inputs.py

drift:
	$(PYTHON) tools/audit/check_no_drift.py

isa:
	$(PYTHON) tests/isa/run.py
	$(PYTHON) tests/isa/fpu.py

oracle:
	$(PYTHON) tools/oracle/lockstep.py --frames $(or $(FRAMES),300) --verify $(or $(VERIFY),1)
