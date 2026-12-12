CFLAGS ?= -std=c11 -O3 -march=native -fno-math-errno -ffp-contract=off -fPIC -Wall -Wextra -Wpedantic
PYTHON ?= python3

.PHONY: all proof test test-modes clean

all: build/pdf.so build/glyphs.so build/cluster.so build/check.so

build:
	mkdir -p $@

build/pdf.so: native/pdf.c | build
	$(CC) $(CFLAGS) -shared -o $@ $< $$(pkg-config --cflags --libs pdfio) -DCAD_LIBDEFLATE -ldeflate -lm

build/%.so: native/%.c | build
	$(CC) $(CFLAGS) -shared -o $@ $< -lm

build/check.so: formal/Check.lean native/proof.c lean-toolchain | build
	lean -DwarningAsError=true -c build/check.c $<
	"$$(lean --print-prefix)/bin/leanc" -O2 -shared -fPIC -o $@ build/check.c native/proof.c -lleanshared -Wl,-z,defs -Wl,-rpath,"$$(lean --print-prefix)/lib/lean"

proof: build/check.so

test: all
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -I -B verify.py

test-modes: all
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -I -B verify.py
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -I -O -B verify.py
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -I -B -W error verify.py

clean:
	rm -rf build/pdf.so build/glyphs.so build/cluster.so build/check.so build/check.c build/char_cnn
