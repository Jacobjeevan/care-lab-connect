//go:build !windows

package main

import (
	"errors"
	"os"
)

func privateDir(path string) error {
	s, e := os.Lstat(path)
	if e != nil {
		return e
	}
	if !s.IsDir() || s.Mode().Perm()&0077 != 0 {
		return errors.New("state directory requires mode 0700")
	}
	return nil
}
