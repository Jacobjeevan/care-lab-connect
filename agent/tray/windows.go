//go:build windows

package main

import (
	"errors"
	"os/exec"

	"golang.org/x/sys/windows"
)

// serviceRunning asks only for query rights, which a signed-in user has without elevation.
func serviceRunning() error {
	scm, err := windows.OpenSCManager(nil, nil, windows.SC_MANAGER_CONNECT)
	if err != nil {
		return errors.New("cannot read Windows services")
	}
	defer windows.CloseServiceHandle(scm)
	name, _ := windows.UTF16PtrFromString("CareLabConnect")
	svc, err := windows.OpenService(scm, name, windows.SERVICE_QUERY_STATUS)
	if err != nil {
		return errors.New("gateway service is not installed")
	}
	defer windows.CloseServiceHandle(svc)
	var s windows.SERVICE_STATUS
	if windows.QueryServiceStatus(svc, &s) != nil || s.CurrentState != windows.SERVICE_RUNNING {
		return errors.New("gateway service is stopped")
	}
	return nil
}

func openURL(url string) {
	exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", url).Start()
}
