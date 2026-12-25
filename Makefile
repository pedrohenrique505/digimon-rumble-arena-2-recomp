-include local.mk
export DRA2_ISO DRA2_BIOS

PYTHON ?= $(if $(wildcard .cache/venv/bin/python),.cache/venv/bin/python,python3)
JOBS ?= 5

.PHONY: check inputs drift isa fpu repo patches ci ci-full build oracle hooks

check: inputs drift isa fpu

inputs:
	$(PYTHON) tools/audit/check_inputs.py

drift:
	$(PYTHON) tools/audit/check_no_drift.py

isa:
	$(PYTHON) tests/isa/run.py

fpu:
	$(PYTHON) tests/isa/fpu.py

repo:
	$(PYTHON) tools/audit/check_repo.py

patches:
	tools/apply_upstream_patches.sh --check

ci: repo patches check

ci-full: ci oracle

build: ci
	cmake --build build --target dra2 -j$(JOBS)

oracle: $(if $(filter ci-full,$(MAKECMDGOALS)),build)
	$(PYTHON) tools/oracle/lockstep.py --frames $(or $(FRAMES),300) --verify $(or $(VERIFY),1) $(if $(PAD),--pad $(PAD))

hooks:
	git config core.hooksPath tools/hooks
