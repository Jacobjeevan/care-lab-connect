//go:build !windows

package main

import "errors"

func serviceRun(path string) error { return errors.New("use run under systemd") }
