PYTHON ?= $(if $(wildcard .cache/venv/bin/python),.cache/venv/bin/python,python3)

.PHONY: check inputs drift isa fpu oracle

check: inputs drift isa fpu

inputs:
	$(PYTHON) tools/audit/check_inputs.py

drift:
	$(PYTHON) tools/audit/check_no_drift.py

isa:
	$(PYTHON) tests/isa/run.py

fpu:
	$(PYTHON) tests/isa/fpu.py

oracle:
	$(PYTHON) tools/oracle/lockstep.py --frames $(or $(FRAMES),300) --verify $(or $(VERIFY),1)
