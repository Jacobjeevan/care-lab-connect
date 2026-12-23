//go:build !windows

package main

import "errors"

func serviceRunning() error { return errors.New("only runs on Windows") }

func openURL(string) {}
