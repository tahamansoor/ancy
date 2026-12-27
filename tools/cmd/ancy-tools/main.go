// Command ancy-tools is the single binary holding ancy's tools.
package main

import (
	"fmt"
	"os"

	"ancy/tools/internal/files"
	"ancy/tools/internal/protocol"
	"ancy/tools/internal/search"
	"ancy/tools/internal/shell"
)

const version = "0.1.0"

var tools = map[string]protocol.Tool{
	"read":   files.Read,
	"write":  files.Write,
	"edit":   files.Edit,
	"search": search.Search,
	"shell":  shell.Run,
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
