CFLAGS ?= -std=c11 -O3 -march=native -fno-math-errno -ffp-contract=off -fPIC -Wall -Wextra -Wpedantic
PYTHON ?= python3

.PHONY: all proof test test-modes test-sanitize clean

all: build/pdf.so build/glyphs.so build/cluster.so build/planar_l1_stock.so build/check.so

build:
	mkdir -p $@

build/pdf.so: native/pdf.c | build
	$(CC) $(CFLAGS) -shared -o $@ $< $$(pkg-config --cflags --libs pdfio) -DCAD_LIBDEFLATE -ldeflate -lm

build/planar_l1_stock.so: native/planar_l1.h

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

# Isolate the instrumented library from the ordinary Python loaders.
test-sanitize:
	mkdir -p build/sanitize/build build/sanitize/blueprint_engine build/sanitize/tests
	cp blueprint_engine/*.py build/sanitize/blueprint_engine/
	cp tests/test_*routing*.py tests/test_pricing.py tests/test_delayed_stock.py tests/test_stock_audit.py build/sanitize/tests/
	$(CC) -std=c11 -O3 -Wall -Wextra -Werror -Wpedantic -fPIC -shared -fno-omit-frame-pointer \
	    -fsanitize=address,undefined native/planar_l1_stock.c -o build/sanitize/build/planar_l1_stock.so
	cd build/sanitize && ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 \
	    LD_PRELOAD="$$($(CC) -print-file-name=libasan.so)" $(PYTHON) -B -m unittest discover -s tests

clean:
	rm -rf build/pdf.so build/glyphs.so build/cluster.so build/planar_l1_stock.so build/check.so build/check.c build/char_cnn build/sanitize
