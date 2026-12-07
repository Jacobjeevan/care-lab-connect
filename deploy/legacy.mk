SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.ONESHELL:
.DEFAULT_GOAL := help
.NOTPARALLEL:
.PHONY: help setup start seed demo interactive test acceptance verify schema build-agent stop teardown

help:
	@echo 'setup  start  seed  demo  interactive  test  acceptance  verify  schema  build-agent  stop  teardown'

setup:
	source deploy/env.sh
	bash scripts/setup.sh
	bash scripts/go-toolchain.sh
	bash deploy/legacy-ui.sh
	bash "$$LABCONNECT_LEGACY_UI/setup-host.sh"

start:
	source deploy/env.sh
	docker compose up -d --wait
	python scripts/service.py start terminology api worker
	python scripts/wait_ready.py

seed: start
	source deploy/env.sh
	python -m tests.acceptance.seed

build-agent:
	source deploy/env.sh
	bash deploy/agent/build.sh

demo: acceptance
	source deploy/env.sh
	python scripts/service.py start ui

schema:
	source deploy/env.sh
	python scripts/openapi.py --check

test:
	source deploy/env.sh
	python scripts/verify.py

acceptance: start build-agent
	source deploy/env.sh
	python -m tests.acceptance.run
	python scripts/service.py start ui
	npm --prefix "$$LABCONNECT_LEGACY_UI" run test:operator:federated -- --record
	python -m tests.acceptance.site_config
	python scripts/check_logs.py
	python scripts/restore_check.py

interactive: seed build-agent
	source deploy/env.sh
	python scripts/service.py start ui
	python -m tests.acceptance.run --interactive

verify: setup test acceptance

stop:
	source deploy/env.sh
	python scripts/service.py stop ui api worker terminology
	docker compose stop

teardown:
	bash scripts/teardown.sh
