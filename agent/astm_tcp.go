package main

import (
	"context"
	"errors"
	"net"
	"os"
	"time"
)

// ASTM over TCP: framing, ACKs and custody are the serial path's (astmLink); only the
// byte stream differs.

// polled makes a socket read like the serial port: a quiet line returns 0 bytes, not an error.
type polled struct{ net.Conn }

func (p polled) Read(b []byte) (int, error) {
	_ = p.SetReadDeadline(time.Now().Add(250 * time.Millisecond))
	n, e := p.Conn.Read(b)
	if errors.Is(e, os.ErrDeadlineExceeded) {
		return n, nil
	}
	return n, e
}

func (p polled) Write(b []byte) (int, error) {
	_ = p.SetWriteDeadline(time.Now().Add(responseTimeout))
	return p.Conn.Write(b)
}

func (a *agent) astmSession(ctx context.Context, d device, c net.Conn) error {
	defer c.Close()
	if !d.can("results") {
		return errBoundary
	}
	stop := context.AfterFunc(ctx, func() { _ = c.Close() })
	defer stop()
	a.connected(d.ID, true)
	defer a.connected(d.ID, false)
	return a.astmLink(ctx, d, polled{c})
}
