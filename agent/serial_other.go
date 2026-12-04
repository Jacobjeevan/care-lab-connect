//go:build !linux

package main

import (
	"io"
	"time"

	"go.bug.st/serial"
)

func openSerialReceiver(path string) (io.ReadWriteCloser, error) {
	p, err := serial.Open(path, &serial.Mode{BaudRate: 9600, DataBits: 8, Parity: serial.NoParity, StopBits: serial.OneStopBit})
	if err != nil {
		return nil, err
	}
	if err = p.SetReadTimeout(250 * time.Millisecond); err != nil {
		_ = p.Close()
		return nil, err
	}
	return p, nil
}
