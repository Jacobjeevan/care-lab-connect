package main

import (
	"bufio"
	"bytes"
	"context"
	"net"
	"os"
	"os/exec"
	"os/signal"
	"syscall"
	"testing"
	"time"
)

// Limit this child process's maximum file size to induce a real syscall failure
// during spool growth, without consuming the host's available space.
func TestSpoolGrowthFailureWithholdsCommitACK(t *testing.T) {
	if os.Getenv("LC_TEST_FILE_LIMIT_CHILD") != "1" {
		cmd := exec.Command(os.Args[0], "-test.run", "^TestSpoolGrowthFailureWithholdsCommitACK$")
		cmd.Env = append(os.Environ(), "LC_TEST_FILE_LIMIT_CHILD=1")
		if output, e := cmd.CombinedOutput(); e != nil {
			t.Fatalf("child: %v\n%s", e, output)
		}
		return
	}
	d := peer("cbc-hl7-v1", "cbc")
	s := storage(t)
	signal.Ignore(syscall.SIGXFSZ)
	limit := syscall.Rlimit{Cur: 65536, Max: 65536}
	if e := syscall.Setrlimit(syscall.RLIMIT_FSIZE, &limit); e != nil {
		t.Fatal(e)
	}
	a := &agent{store: s, health: map[string]heartbeat{}, active: map[string]int{}}
	wire := []byte(vectors(t, "cbc")["result"])
	large := append([]byte{}, wire[:len(wire)-2]...)
	large = append(large, bytes.Repeat([]byte("OBX|1|ST|SYNTHETIC||V\r"), 16384)...)
	large = append(large, 28, 13)
	client, edge := net.Pipe()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	go func() { done <- a.session(ctx, d, edge) }()
	client.SetDeadline(time.Now().Add(5 * time.Second))
	if _, e := client.Write(large); e != nil {
		t.Fatal(e)
	}
	ack, e := readMLLP(bufio.NewReader(client))
	if e != nil {
		t.Fatal(e)
	}
	if !bytes.Contains(ack, []byte("MSA|CE|MSG-031\r")) {
		t.Fatal("commit ACK without sufficient storage")
	}
	client.Close()
	if e := <-done; e == nil {
		t.Fatal("spool write unexpectedly succeeded")
	}
	if _, ok, e := s.next(); ok || e != nil {
		t.Fatal("failed write left a partial queue item")
	}
}
