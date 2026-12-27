package files

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"io"
	"io/fs"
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

// load returns the content and permissions of a text file inside root.
func load(root, path string) ([]byte, fs.FileMode, error) {
	f, err := open(root, path)
	if err != nil {
		return nil, 0, err
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil {
		return nil, 0, protocol.Errorf("io_error", "%v", err)
	}
	data, err := io.ReadAll(io.LimitReader(f, maxFileBytes+1))
	if err != nil {
		return nil, 0, protocol.Errorf("io_error", "reading %s: %v", path, err)
	}
	return data, info.Mode().Perm(), checkText(path, data)
}

// checkText applies the limits every file that ancy reads or writes must meet.
func checkText(path string, data []byte) error {
	if len(data) > maxFileBytes {
		return protocol.Errorf("too_large", "%s is larger than %d bytes", path, maxFileBytes)
	}
	if !utf8.Valid(data) || bytes.IndexByte(data, 0) >= 0 {
		return protocol.Errorf("not_text", "%s is not a UTF-8 text file", path)
	}
	return nil
}

func hashOf(data []byte) string {
	return fmt.Sprintf("sha256:%x", sha256.Sum256(data))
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

	data, _, err := load(root, *a.Path)
	if err != nil {
		return nil, err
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
		Hash:       hashOf(data),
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
