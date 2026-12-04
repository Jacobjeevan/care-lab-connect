//go:build linux

package main

import (
	"errors"
	"io"
	"os"
	"time"

	"golang.org/x/sys/unix"
)

// The lock belongs to this open file description. Both normal close and process
// death release it while a connected instrument (or PTY master) remains powered.
type linuxReceiver struct{ fd int }

func openSerialReceiver(path string) (io.ReadWriteCloser, error) {
	fd, err := unix.Open(path, unix.O_RDWR|unix.O_NOCTTY|unix.O_NONBLOCK|unix.O_CLOEXEC, 0)
	if err != nil {
		return nil, err
	}
	p := &linuxReceiver{fd: fd}
	if err := p.configure(); err != nil {
		_ = p.Close()
		return nil, err
	}
	return p, nil
}

func (p *linuxReceiver) configure() error {
	var st unix.Stat_t
	if err := unix.Fstat(p.fd, &st); err != nil {
		return err
	}
	if st.Mode&unix.S_IFMT != unix.S_IFCHR {
		return errors.New("serial port must be a character device")
	}
	if err := unix.Flock(p.fd, unix.LOCK_EX|unix.LOCK_NB); err != nil {
		return err
	}
	t, err := unix.IoctlGetTermios(p.fd, unix.TCGETS)
	if err != nil {
		return err
	}
	// The chemistry reference line is raw 9600 8N1. In particular the adapter
	// must never interpret ASTM ETX as a terminal signal or translate CR/LF.
	t.Iflag = 0
	t.Oflag = 0
	t.Lflag = 0
	t.Cflag &^= unix.CSIZE | unix.CSTOPB | unix.PARENB | unix.PARODD | unix.CMSPAR | unix.CRTSCTS | unix.CBAUD | unix.CIBAUD
	t.Cflag |= unix.CS8 | unix.CLOCAL | unix.CREAD | unix.B9600
	t.Ispeed = unix.B9600
	t.Ospeed = unix.B9600
	t.Cc[unix.VMIN] = 1
	t.Cc[unix.VTIME] = 0
	return unix.IoctlSetTermios(p.fd, unix.TCSETS, t)
}

func (p *linuxReceiver) ready(events int16, timeout time.Duration) (bool, error) {
	deadline := time.Now().Add(timeout)
	fds := []unix.PollFd{{Fd: int32(p.fd), Events: events}}
	for {
		left := time.Until(deadline)
		if left <= 0 {
			return false, nil
		}
		n, err := unix.Poll(fds, int((left+time.Millisecond-1)/time.Millisecond))
		if errors.Is(err, unix.EINTR) {
			continue
		}
		if err != nil {
			return false, err
		}
		if n == 0 {
			return false, nil
		}
		if fds[0].Revents&events != 0 {
			return true, nil
		}
		return false, io.ErrUnexpectedEOF
	}
}

func (p *linuxReceiver) Read(dst []byte) (int, error) {
	ok, err := p.ready(unix.POLLIN, 250*time.Millisecond)
	if !ok || err != nil {
		return 0, err
	}
	n, err := unix.Read(p.fd, dst)
	if errors.Is(err, unix.EINTR) || errors.Is(err, unix.EAGAIN) {
		return 0, nil
	}
	if err != nil {
		return 0, err
	}
	if n == 0 {
		return 0, io.EOF
	}
	return n, nil
}

func (p *linuxReceiver) Write(src []byte) (int, error) {
	ok, err := p.ready(unix.POLLOUT, responseTimeout)
	if err != nil {
		return 0, err
	}
	if !ok {
		return 0, os.ErrDeadlineExceeded
	}
	n, err := unix.Write(p.fd, src)
	if n < 0 {
		return 0, err
	}
	return n, err
}

func (p *linuxReceiver) Close() error { return unix.Close(p.fd) }
