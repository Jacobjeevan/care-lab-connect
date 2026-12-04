package main

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"testing"
	"time"

	"golang.org/x/sys/unix"
)

// A real kernel PTY stays connected across SIGKILL. It must reject the second
// cooperating owner while the first is alive, then immediately accept a restart.
func TestLinuxSerialRetainsPortAcrossProcessCrash(t *testing.T) {
	if path := os.Getenv("LC_TEST_SERIAL_CHILD"); path != "" {
		line, err := openSerialReceiver(path)
		if err != nil {
			t.Fatal(err)
		}
		defer line.Close()
		signal := os.NewFile(3, "ready")
		if _, err := signal.Write([]byte{1}); err != nil {
			t.Fatal(err)
		}
		signal.Close()
		var b [32]byte
		for {
			n, err := line.Read(b[:])
			if err != nil {
				t.Fatal(err)
			}
			if n > 0 {
				if err := writeAll(line, b[:n]); err != nil {
					t.Fatal(err)
				}
			}
		}
	}
	fd, err := unix.Open("/dev/ptmx", unix.O_RDWR|unix.O_NOCTTY|unix.O_NONBLOCK|unix.O_CLOEXEC, 0)
	if err != nil {
		t.Fatal(err)
	}
	master := os.NewFile(uintptr(fd), "pty-master")
	defer master.Close()
	if err = unix.IoctlSetPointerInt(fd, unix.TIOCSPTLCK, 0); err != nil {
		t.Fatal(err)
	}
	index, err := unix.IoctlGetInt(fd, unix.TIOCGPTN)
	if err != nil {
		t.Fatal(err)
	}
	path := fmt.Sprintf("/dev/pts/%d", index)
	r, w, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	defer r.Close()
	child := exec.Command(os.Args[0], "-test.run", "^TestLinuxSerialRetainsPortAcrossProcessCrash$")
	child.Env = append(os.Environ(), "LC_TEST_SERIAL_CHILD="+path)
	child.ExtraFiles = []*os.File{w}
	if err := child.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = child.Process.Kill(); _ = child.Wait() })
	w.Close()
	r.SetReadDeadline(time.Now().Add(4 * time.Second))
	var signal [1]byte
	if _, err := io.ReadFull(r, signal[:]); err != nil {
		t.Fatal(err)
	}
	line, err := openSerialReceiver(path)
	if err == nil {
		line.Close()
		t.Fatal("second live serial owner succeeded")
	}
	if !errors.Is(err, unix.EWOULDBLOCK) {
		t.Fatal(err)
	}
	probe := []byte{enq, stx, etb, etx, ack, nak, eot, '\r', '\n'}
	if _, err := master.Write(probe); err != nil {
		t.Fatal(err)
	}
	actual := make([]byte, len(probe))
	master.SetReadDeadline(time.Now().Add(3 * time.Second))
	if _, err = io.ReadFull(master, actual); err != nil || !bytes.Equal(actual, probe) {
		t.Fatal("nontransparent wire", err)
	}
	if err := child.Process.Kill(); err != nil {
		t.Fatal(err)
	}
	_ = child.Wait()
	line, err = openSerialReceiver(path)
	if err != nil {
		t.Fatal("serial listener failed after process death", err)
	}
	defer line.Close()
	p := line.(*linuxReceiver)
	settings, err := unix.IoctlGetTermios(p.fd, unix.TCGETS)
	if err != nil {
		t.Fatal(err)
	}
	if settings.Cflag&unix.CBAUD != unix.B9600 || settings.Cflag&unix.CSIZE != unix.CS8 || settings.Cflag&(unix.CSTOPB|unix.PARENB|unix.CRTSCTS) != 0 || settings.Iflag != 0 || settings.Oflag != 0 || settings.Lflag != 0 {
		t.Fatal("line did not retain raw 9600 8N1")
	}
	if _, err = master.Write([]byte{enq}); err != nil {
		t.Fatal(err)
	}
	if n, err := line.Read(signal[:]); err != nil || n != 1 || signal[0] != enq {
		t.Fatal("restarted receiver did not read ENQ")
	}
	if _, err = line.Write([]byte{ack}); err != nil {
		t.Fatal(err)
	}
	if _, err = io.ReadFull(master, signal[:]); err != nil || signal[0] != ack {
		t.Fatal("restarted receiver failed to exchange ACK")
	}
}
