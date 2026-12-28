# COMP2040 ossim. Builds with gcc or clang on Linux, macOS and WSL.
CC      ?= cc
CFLAGS  ?= -std=c99 -Wall -Wextra -Werror -O2 -g -Iinclude
SRC      = $(wildcard src/*.c)
OBJ      = $(SRC:src/%.c=build/%.o)
BIN      = ossim

all: $(BIN)

$(BIN): $(OBJ)
	$(CC) $(CFLAGS) -o $@ $^

build/%.o: src/%.c include/*.h | build
	$(CC) $(CFLAGS) -c -o $@ $<

build:
	mkdir -p build

build/policy_edges: tests/policy_edges.c $(filter-out build/main.o,$(OBJ))
	$(CC) $(CFLAGS) -o $@ $^

# Paging edge checks; an extra prerequisite of test (its recipe is below).
build/mem_edges: tests/mem_edges.c $(filter-out build/main.o,$(OBJ))
	$(CC) $(CFLAGS) -o $@ $^
test: build/mem_edges

build/deadlock_snapshot: tests/deadlock_snapshot.c src/sync.c src/process.c src/queue.c src/util.c | build
	$(CC) $(CFLAGS) -o $@ $^

build/deadlock_recovery: tests/deadlock_recovery.c $(filter-out build/main.o,$(OBJ))
	$(CC) $(CFLAGS) -o $@ $^

build/deadlock_restart: tests/deadlock_restart.c $(filter-out build/main.o,$(OBJ))
	$(CC) $(CFLAGS) -o $@ $^

test: $(BIN) build/policy_edges build/deadlock_snapshot build/deadlock_recovery build/deadlock_restart
	sh tests/run.sh

# Experiment CSV files, then figures (PNG and PDF); the figures need matplotlib.
plots: $(BIN)
	python3 tools/run_experiments.py
	python3 tools/plot_experiments.py

# One HTML file that replays prepared runs: open reports/viewer.html.
viewer: $(BIN)
	python3 tools/build_viewer.py

clean:
	rm -rf build $(BIN)

.PHONY: all test plots viewer clean
