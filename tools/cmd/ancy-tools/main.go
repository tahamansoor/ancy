// Command ancy-tools is the single binary holding ancy's tools.
package main

import (
	"encoding/json"
	"fmt"
	"os"

	"ancy/tools/internal/protocol"
)

const version = "0.1.0"

var tools = map[string]protocol.Tool{
	"ping": ping,
}

// ping is a dummy tool that proves the bridge works.
func ping(_ string, args json.RawMessage) (any, error) {
	var a struct {
		Message string `json:"message"`
	}
	if err := protocol.DecodeArgs(args, &a); err != nil {
		return nil, err
	}
	return map[string]string{"message": a.Message}, nil
}

func main() {
	if len(os.Args) == 2 {
		switch os.Args[1] {
		case "version":
			fmt.Println("ancy-tools", version)
			return
		case "call":
			if err := protocol.Serve(os.Stdin, os.Stdout, tools); err != nil {
				fmt.Fprintln(os.Stderr, "ancy-tools:", err)
				os.Exit(1)
			}
			return
		}
	}
	fmt.Fprintln(os.Stderr, "usage: ancy-tools version|call")
	os.Exit(2)
}
