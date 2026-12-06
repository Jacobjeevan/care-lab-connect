SHELL := /bin/bash
.DEFAULT_GOAL := help
.NOTPARALLEL:
.PHONY: help setup start stock seed demo interactive test acceptance verify schema build-agent stop teardown

help:
	@echo 'Standalone lab: make demo, make interactive, make verify, make teardown'
	@echo 'Existing CARE site: see docs/standalone.md'

setup stock seed schema build-agent stop teardown:
	@bash deploy/standalone/run.sh $@

test: setup build-agent
	@bash deploy/standalone/run.sh test

start:
	@bash deploy/standalone/run.sh service

demo: setup stock seed build-agent start
	@bash deploy/standalone/run.sh acceptance

interactive: setup stock seed build-agent start
	@bash deploy/standalone/run.sh interactive

acceptance: build-agent start
	@bash deploy/standalone/run.sh acceptance

verify: setup stock seed build-agent start test acceptance
