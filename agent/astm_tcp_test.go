package main

import (
	"bytes"
	"context"
	"net"
	"testing"
	"time"
)

// astmFrames splits a vector session into ENQ, each frame and EOT, as the analyzer sends them.
func astmFrames(wire string) [][]byte {
	b := []byte(wire)
	parts := [][]byte{b[:1]}
	for rest := b[1 : len(b)-1]; len(rest) > 0; {
		i := bytes.Index(rest, []byte("\r\n")) + 2
		parts = append(parts, rest[:i])
		rest = rest[i:]
	}
	return append(parts, b[len(b)-1:])
}

func TestASTMOverTCPKeepsTheConnectionAcrossMessages(t *testing.T) {
	probe, e := net.Listen("tcp", "127.0.0.1:0")
	if e != nil {
		t.Fatal(e)
	}
	addr := probe.Addr().String()
	probe.Close()
	a := &agent{store: storage(t), health: map[string]heartbeat{}, active: map[string]int{}}
	d := device{ID: "gx", Status: "simulated", Profile: "astm-tcp-test-v1", Gateway: gateway{Handler: "astm"}, Capabilities: []string{"results"},
		Connection: connection{Transport: "astm-tcp", Listen: addr, PeerIP: "127.0.0.1"}}
	if e := d.validate(); e != nil {
		t.Fatal(e)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() { done <- astmFamily{}.serve(ctx, a, d) }()
	var c net.Conn
	for deadline := time.Now().Add(2 * time.Second); time.Now().Before(deadline); time.Sleep(20 * time.Millisecond) {
		if c, e = net.Dial("tcp", addr); e == nil {
			break
		}
	}
	if c == nil {
		t.Fatal(e)
	}
	_ = c.SetDeadline(time.Now().Add(5 * time.Second))
	send := func(b []byte) byte {
		t.Helper()
		if _, e := c.Write(b); e != nil {
			t.Fatal(e)
		}
		if b[0] == eot {
			return 0
		}
		reply := make([]byte, 1)
		if _, e := c.Read(reply); e != nil {
			t.Fatal(e)
		}
		return reply[0]
	}
	v := vectors(t, "chem")
	session := "\x05" + v["frame1"] + v["frame2"] + "\x04"
	for _, name := range []string{"first", "second"} {
		frames := astmFrames(session)
		for i, f := range frames {
			if got := send(f); i < len(frames)-1 && got != ack {
				t.Fatalf("%s frame %d: reply %d", name, i, got)
			}
			if i == 1 {
				// A corrupted retransmission is refused and the line carries on.
				bad := append([]byte{}, f...)
				bad[3] ^= 1
				if got := send(bad); got != nak {
					t.Fatalf("bad checksum answered %d", got)
				}
			}
		}
		var r receipt
		for deadline := time.Now().Add(2 * time.Second); time.Now().Before(deadline); time.Sleep(10 * time.Millisecond) {
			if r, e = capture(a.store); e == nil {
				break
			}
		}
		if string(r.Wire) != session || r.Profile != d.Profile {
			t.Fatalf("%s not captured intact: %q", name, r.Wire)
		}
		it, _, _ := a.store.next()
		if e := a.store.finish(it, true); e != nil {
			t.Fatal(e)
		}
	}
	if !a.stat("gx").Connected {
		t.Fatal("always-on connection not reported")
	}
	c.Close()
	cancel()
	<-done
}

func TestASTMOverTCPBindingChecks(t *testing.T) {
	d := device{ID: "gx", Profile: "astm-tcp-test-v1", Gateway: gateway{Handler: "astm"}, Capabilities: []string{"results"},
		Connection: connection{Transport: "astm-tcp", Listen: "0.0.0.0:3031", PeerIP: "192.0.2.10"}}
	if e := d.validate(); e != nil {
		t.Fatal(e)
	}
	for _, bad := range []func(*device){
		func(d *device) { d.Connection.Transport = "mllp" },
		func(d *device) { d.Connection.PeerIP = "" },
		func(d *device) { d.Capabilities = append(d.Capabilities, "query") },
		func(d *device) { d.Gateway.Options = []string{"long-msa"} },
		func(d *device) { d.Gateway.Handler = "" },
	} {
		x := d
		x.Capabilities = append([]string{}, d.Capabilities...)
		bad(&x)
		if x.validate() == nil {
			t.Fatalf("accepted %+v", x)
		}
	}
}
