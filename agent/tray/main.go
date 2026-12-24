// Command labconnect-tray shows whether Lab Connect is running on a lab PC.
package main

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"flag"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"net/http"
	"strings"
	"time"

	"fyne.io/systray"
)

type health struct {
	WorkerRunning bool `json:"worker_running"`
	CareReachable bool `json:"care_reachable"`
	HeldSamples   int  `json:"held_samples"`
}

var (
	green = color.RGBA{0x1e, 0x8e, 0x3e, 0xff}
	amber = color.RGBA{0xf2, 0x99, 0x00, 0xff}
	red   = color.RGBA{0xd9, 0x30, 0x25, 0xff}
)

func main() {
	console := flag.String("console", "https://localhost", "console URL")
	flag.Parse()
	url := strings.TrimRight(*console, "/")
	systray.Run(func() {
		systray.SetTitle("CARE Lab Connect")
		open := systray.AddMenuItem("Open console", "")
		quit := systray.AddMenuItem("Quit", "")
		go func() {
			for {
				select {
				case <-open.ClickedCh:
					openURL(url)
				case <-quit.ClickedCh:
					systray.Quit()
				}
			}
		}()
		go func() {
			for {
				h, err := fetch(url)
				shade, reason := status(serviceRunning(), h, err)
				systray.SetIcon(icon(shade))
				systray.SetTooltip("Lab Connect: " + reason)
				time.Sleep(30 * time.Second)
			}
		}()
	}, nil)
}

func fetch(url string) (*health, error) {
	client := http.Client{Timeout: 10 * time.Second}
	resp, err := client.Get(url + "/health/status/")
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("HTTP %d", resp.StatusCode)
	}
	var h health
	return &h, json.NewDecoder(resp.Body).Decode(&h)
}

func status(service error, h *health, err error) (color.RGBA, string) {
	switch {
	case service != nil:
		return red, service.Error()
	case err != nil:
		return red, "console is not answering"
	case !h.WorkerRunning:
		return amber, "worker is not running"
	case !h.CareReachable:
		return amber, "CARE could not be reached"
	case h.HeldSamples == 1:
		return amber, "1 sample held in Clinical review"
	case h.HeldSamples > 1:
		return amber, fmt.Sprintf("%d samples held in Clinical review", h.HeldSamples)
	}
	return green, "running"
}

// icon draws a filled circle and wraps the PNG in a one-image ICO, which Windows accepts.
func icon(shade color.RGBA) []byte {
	const size = 32
	img := image.NewRGBA(image.Rect(0, 0, size, size))
	for y := range size {
		for x := range size {
			if dx, dy := 2*x-size+1, 2*y-size+1; dx*dx+dy*dy <= (size-2)*(size-2) {
				img.Set(x, y, shade)
			}
		}
	}
	var p bytes.Buffer
	png.Encode(&p, img)
	ico := []byte{0, 0, 1, 0, 1, 0, size, size, 0, 0, 1, 0, 32, 0}
	ico = binary.LittleEndian.AppendUint32(ico, uint32(p.Len()))
	ico = binary.LittleEndian.AppendUint32(ico, 22)
	return append(ico, p.Bytes()...)
}
