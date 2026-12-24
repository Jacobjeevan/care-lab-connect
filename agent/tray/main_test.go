package main

import (
	"bytes"
	"errors"
	"image/color"
	"image/png"
	"testing"
)

func TestStatus(t *testing.T) {
	ok := &health{WorkerRunning: true, CareReachable: true}
	cases := []struct {
		service error
		h       *health
		err     error
		shade   any
		reason  string
	}{
		{nil, ok, nil, green, "running"},
		{errors.New("gateway service is stopped"), ok, nil, red, "gateway service is stopped"},
		{nil, nil, errors.New("refused"), red, "console is not answering"},
		{nil, &health{CareReachable: true}, nil, amber, "worker is not running"},
		{nil, &health{WorkerRunning: true}, nil, amber, "CARE could not be reached"},
		{nil, &health{WorkerRunning: true, CareReachable: true, HeldSamples: 3}, nil, amber, "3 samples held in Clinical review"},
	}
	for _, c := range cases {
		shade, reason := status(c.service, c.h, c.err)
		if shade != c.shade || reason != c.reason {
			t.Errorf("got %v %q, want %v %q", shade, reason, c.shade, c.reason)
		}
	}
}

func TestIconIsPNGInsideICO(t *testing.T) {
	ico := icon(green)
	if !bytes.Equal(ico[:6], []byte{0, 0, 1, 0, 1, 0}) {
		t.Fatal("not an ICO header")
	}
	img, err := png.Decode(bytes.NewReader(ico[22:]))
	at := func(x, y int) color.Color { return color.RGBAModel.Convert(img.At(x, y)) }
	if err != nil || at(16, 16) != green || at(0, 0) == green {
		t.Fatalf("bad icon image: %v", err)
	}
}
