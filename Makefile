PYTHON ?= python3

.PHONY: build build-python build-go test clean

build: build-python build-go

build-python:
	test -d .venv || $(PYTHON) -m venv .venv
	.venv/bin/pip install --quiet -e .

build-go:
	cd tools && go build -o ../bin/ancy-tools ./cmd/ancy-tools

clean:
	rm -rf .venv bin build dist src/*.egg-info

test: build
	cd tools && go vet ./... && go test ./...
	.venv/bin/python -m unittest discover -s tests
