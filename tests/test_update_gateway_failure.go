// Native service smoke fixture: version preflight succeeds, service startup fails.
package main

import (
	"fmt"
	"os"
)

var releaseVersion = "dev"

func main() {
	if len(os.Args) == 2 && os.Args[1] == "version" {
		fmt.Printf("labconnect-agent release %s contract 1\n", releaseVersion)
		return
	}
	os.Exit(42)
}
