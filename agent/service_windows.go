//go:build windows

package main

import (
	"context"
	"golang.org/x/sys/windows/svc"
)

type windowsService struct{ path string }

func (s windowsService) Execute(_ []string, commands <-chan svc.ChangeRequest, updates chan<- svc.Status) (bool, uint32) {
	updates <- svc.Status{State: svc.StartPending}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	go func() { done <- runConfig(ctx, s.path) }()
	current := svc.Status{State: svc.Running, Accepts: svc.AcceptStop | svc.AcceptShutdown}
	updates <- current
	for {
		select {
		case c := <-commands:
			switch c.Cmd {
			case svc.Interrogate:
				updates <- current
			case svc.Stop, svc.Shutdown:
				current = svc.Status{State: svc.StopPending}
				updates <- current
				cancel()
			}
		case err := <-done:
			if err != nil {
				return true, 1
			}
			return false, 0
		}
	}
}
func serviceRun(path string) error { return svc.Run("CareLabConnect", windowsService{path}) }
