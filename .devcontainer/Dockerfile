# Dev container for elf-playground: 1802 programs for the COSMAC Elf, the
# elfsim emulator and debugger (bin/elf), and its tests. Python only.
FROM mcr.microsoft.com/devcontainers/base:ubuntu-24.04

# poppler-utils: pdftotext/pdftoppm for the data sheet and manual in reference docs/
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 python3-pip python3-venv python3-pytest \
      make curl ca-certificates git poppler-utils \
 && rm -rf /var/lib/apt/lists/*
