package files

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"io"
	"strings"
	"unicode/utf8"

	"ancy/tools/internal/protocol"
)

const (
	maxFileBytes   = 10 << 20  // larger files are refused
	maxOutputBytes = 100 << 10 // content returned by one call
)

type readResult struct {
	Content    string `json:"content"`
	Hash       string `json:"hash"`
	StartLine  int    `json:"start_line"`
	EndLine    int    `json:"end_line"` // last line included, 0 if none
	TotalLines int    `json:"total_lines"`
	Truncated  bool   `json:"truncated"`
}

// Read returns a file, or a range of its lines, with a hash of the whole file.
func Read(root string, args json.RawMessage) (any, error) {
	var a struct {
		Path      *string `json:"path"`
		StartLine *int    `json:"start_line"`
		EndLine   *int    `json:"end_line"`
	}
	if err := protocol.DecodeArgs(args, &a); err != nil {
		return nil, err
	}
	if a.Path == nil || *a.Path == "" {
		return nil, protocol.Errorf("bad_request", "path is required")
	}
	start := 1
	if a.StartLine != nil {
		start = *a.StartLine
	}
	if start < 1 || (a.EndLine != nil && *a.EndLine < start) {
		return nil, protocol.Errorf("bad_request", "need 1 <= start_line <= end_line")
	}

	f, err := open(root, *a.Path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, maxFileBytes+1))
	if err != nil {
		return nil, protocol.Errorf("io_error", "reading %s: %v", *a.Path, err)
	}
	if len(data) > maxFileBytes {
		return nil, protocol.Errorf("too_large", "%s is larger than %d bytes", *a.Path, maxFileBytes)
	}
	if !utf8.Valid(data) || bytes.IndexByte(data, 0) >= 0 {
		return nil, protocol.Errorf("not_text", "%s is not a UTF-8 text file", *a.Path)
	}

	lines := strings.SplitAfter(string(data), "\n")
	if lines[len(lines)-1] == "" {
		lines = lines[:len(lines)-1]
	}
	total := len(lines)
	if start > max(total, 1) {
		return nil, protocol.Errorf("bad_request", "start_line %d is past the last line (%d)", start, total)
	}
	end := total
	if a.EndLine != nil {
		end = min(*a.EndLine, total)
	}

	res := readResult{
		Hash:       fmt.Sprintf("sha256:%x", sha256.Sum256(data)),
		StartLine:  start,
		TotalLines: total,
	}
	var content strings.Builder
	for n := start; n <= end; n++ {
		line := lines[n-1]
		if content.Len()+len(line) > maxOutputBytes {
			res.Truncated = true
			// A single oversized line is cut, so the call still returns something.
			if content.Len() == 0 {
				cut := maxOutputBytes
				for !utf8.RuneStart(line[cut]) {
					cut--
				}
				content.WriteString(line[:cut])
				res.EndLine = n
			}
			break
		}
		content.WriteString(line)
		res.EndLine = n
	}
	res.Content = content.String()
	return res, nil
}
