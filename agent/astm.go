package main

import (
	"bytes"
	"context"
	"encoding/hex"
	"io"
	"time"

	bolt "go.etcd.io/bbolt"
)

const (
	enq byte = 5
	ack byte = 6
	nak byte = 21
	stx byte = 2
	etx byte = 3
	eot byte = 4
	etb byte = 23
)

type assembly struct {
	Wire     []byte
	Last     []byte
	Next     byte
	Final    bool
	Rejected int
	Updated  time.Time
	Profile  string
	Port     string
}

func archive(tx *bolt.Tx, id string, a assembly, why string) error {
	if e := put(tx, "interrupted", uid(), struct {
		Device, Reason string
		Assembly       assembly
	}{id, why, a}); e != nil {
		return e
	}
	return tx.Bucket([]byte("assembly")).Delete([]byte(id))
}
func validFrame(frame []byte) bool {
	if len(frame) < 8 || len(frame) > 247 || frame[0] != stx || frame[1] < '0' || frame[1] > '7' {
		return false
	}
	n := len(frame) - 5
	if frame[n] != etx && frame[n] != etb {
		return false
	}
	if frame[n+3] != '\r' || frame[n+4] != '\n' {
		return false
	}
	for _, c := range frame[2:n] {
		if c != '\r' && (c < ' ' || c > '~') {
			return false
		}
	}
	var checksum byte
	for _, c := range frame[1 : n+1] {
		checksum += c
	}
	var encoded [2]byte
	hex.Encode(encoded[:], []byte{checksum})
	return bytes.Equal(frame[n+1:n+3], bytes.ToUpper(encoded[:]))
}

// A single transaction covers each positive frame ACK, including its sequence state.
// EOT promotes a complete assembly to an outbox item in that same transaction.
func (s *store) astm(d device, message []byte, now time.Time) (byte, error) {
	if len(message) == 0 {
		return 0, errBoundary
	}
	var reply byte
	e := s.Update(func(tx *bolt.Tx) error {
		var a assembly
		ok, e := value(tx, "assembly", d.ID, &a)
		if e != nil {
			return e
		}
		if ok && (a.Profile != d.Profile || a.Port != d.Connection.Port || now.Before(a.Updated) || now.Sub(a.Updated) > responseTimeout) {
			if e := archive(tx, d.ID, a, "interrupted"); e != nil {
				return e
			}
			ok = false
		}
		switch message[0] {
		case enq:
			if ok && len(a.Last) > 0 {
				if e := archive(tx, d.ID, a, "new_session"); e != nil {
					return e
				}
			}
			a = assembly{Wire: []byte{enq}, Next: '1', Updated: now, Profile: d.Profile, Port: d.Connection.Port}
			reply = ack
			return put(tx, "assembly", d.ID, a)
		case stx:
			reply = nak
			if !ok {
				return nil
			}
			valid := validFrame(message)
			if valid && bytes.Equal(a.Last, message) {
				a.Rejected = 0
				a.Updated = now
				reply = ack
				return put(tx, "assembly", d.ID, a)
			}
			if !valid || a.Next != message[1] || a.Final || len(a.Wire)+len(message)+1 > maxWire {
				a.Rejected++
				if a.Rejected > 3 {
					return archive(tx, d.ID, a, "retry_limit")
				}
				return put(tx, "assembly", d.ID, a)
			}
			a.Rejected = 0
			a.Last = message
			a.Updated = now
			a.Next = '0' + (message[1]-'0'+1)%8
			a.Final = message[len(message)-5] == etx
			a.Wire = append(a.Wire, message...)
			reply = ack
			return put(tx, "assembly", d.ID, a)
		case eot:
			if !ok {
				return nil
			}
			if !a.Final || a.Rejected > 0 {
				return archive(tx, d.ID, a, "incomplete_eot")
			}
			a.Wire = append(a.Wire, eot)
			if e := addReceipt(tx, d, a.Wire, "astm_eot"); e != nil {
				return e
			}
			return tx.Bucket([]byte("assembly")).Delete([]byte(d.ID))
		default:
			reply = nak
			return nil
		}
	})
	if e != nil {
		return nak, e
	}
	return reply, nil
}
func (a *agent) serialLoop(ctx context.Context, d device) error {
	if !d.can("results") {
		return errBoundary
	}
	p, e := openSerialReceiver(d.Connection.Port)
	if e != nil {
		return e
	}
	defer p.Close()
	a.connected(d.ID, true)
	defer a.connected(d.ID, false)
	return a.astmLink(ctx, d, p)
}

// astmLink runs the E1381 receiver over any byte stream (serial port or TCP socket). A Read
// of 0 bytes with no error is an idle poll that lets ctx and the frame deadline be checked.
func (a *agent) astmLink(ctx context.Context, d device, p io.ReadWriter) error {
	var frame []byte
	var discard bool
	var lastByte time.Time
	var input [256]byte
	for ctx.Err() == nil {
		n, e := p.Read(input[:])
		if e != nil {
			return e
		}
		now := time.Now().UTC()
		if len(frame) > 0 && now.Sub(lastByte) > responseTimeout {
			frame = nil
			discard = true
		}
		if n == 0 {
			// A future byte rechecks the persisted deadline before using assembly state.
			// Avoid flushing a transaction on every idle serial poll.
			continue
		}
		for _, c := range input[:n] {
			lastByte = now
			if discard {
				switch c {
				case enq, stx, eot:
					discard = false
				default:
					continue
				}
			}
			var msg []byte
			if len(frame) > 0 {
				frame = append(frame, c)
				if len(frame) > 247 {
					frame = nil
					discard = true
					reply, err := a.store.astm(d, []byte{stx}, now)
					if e := writeAll(p, []byte{reply}); e != nil {
						return e
					}
					if err != nil {
						return err
					}
					continue
				}
				if c != '\n' {
					continue
				}
				msg = frame
				frame = nil
			} else if c == stx {
				frame = []byte{c}
				continue
			} else {
				msg = []byte{c}
			}
			reply, e := a.store.astm(d, msg, now)
			if reply != 0 {
				if err := writeAll(p, []byte{reply}); err != nil {
					return err
				}
			}
			if e != nil {
				return e
			}
			if msg[0] == eot {
				a.seen(d.ID)
			}
		}
	}
	return ctx.Err()
}
func writeAll(w io.Writer, b []byte) error {
	_, e := writeCount(w, b)
	return e
}

func writeCount(w io.Writer, b []byte) (int, error) {
	written := 0
	for written < len(b) {
		n, e := w.Write(b[written:])
		written += n
		if e != nil {
			return written, e
		}
		if n <= 0 {
			return written, io.ErrShortWrite
		}
	}
	return written, nil
}
