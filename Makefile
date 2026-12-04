# elf-playground: emulator tests, listing checks, Intel HEX for loaders
PY ?= python3
ELF := $(PY) bin/elf
LISTINGS := $(wildcard */*.txt)

.PHONY: all test check hex tools clean
all: test

# CPU, listing cross-checks, assembler/disassembler, CLI, and every program's behaviour
test:
	$(PY) -m pytest -q

# Parse every listing; its table, hex dump and byte-per-line copies must agree
check:
	$(ELF) check $(LISTINGS)

# Intel HEX of every listing in build/, for jhitesma/cosmac-loader (cosmac-load send)
hex: $(patsubst %.txt,build/%.hex,$(LISTINGS))
build/%.hex: %.txt elfsim/images.py
	@mkdir -p $(dir $@)
	$(ELF) hex $< -o $@

tools:
	@echo "python3:     $$($(PY) --version 2>&1)"
	@echo "pytest:      $$($(PY) -m pytest --version 2>&1 | head -n1)"
	@echo "pdftotext:   $$(pdftotext -v 2>&1 | head -n1 || echo 'not installed')"
	@echo "gh:          $$(gh --version 2>/dev/null | head -n1 || echo 'not installed')"
	@echo "claude:      $$(claude --version 2>/dev/null || echo 'not installed')"

clean:
	rm -rf build .pytest_cache
