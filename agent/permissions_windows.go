//go:build windows

package main

// The Windows installer creates the directory with a protected ACL for SYSTEM.
func privateDir(path string) error { return nil }
