package main

import (
	"context"
	"net"
)

// ASTM E1381/E1394, results only, over serial at 9600 8N1 (the OHC synthetic chemistry
// reference) or over TCP with the analyzer dialling in and keeping the connection open.
// Both share astmLink.
type astmFamily struct{}

func init() { register(astmFamily{}, "astm") }

func (astmFamily) check(d device) error {
	c := d.Connection
	if d.can("query") || d.can("push") || !d.optionsWithin() {
		return errIdentity
	}
	switch c.Transport {
	case "astm-serial":
		if c.Port != "" && c.Baud == 9600 {
			return nil
		}
	case "astm-tcp":
		if _, _, e := net.SplitHostPort(c.Listen); e == nil && net.ParseIP(c.PeerIP) != nil {
			return nil
		}
	}
	return errIdentity
}

func (astmFamily) serve(ctx context.Context, a *agent, d device) error {
	if d.Connection.Transport == "astm-tcp" {
		return a.accept(ctx, d, a.astmSession)
	}
	return a.serialLoop(ctx, d)
}
