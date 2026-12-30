// Package search finds files by name or content.
package search

import (
	"encoding/json"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"sync"
	"unicode/utf8"

	"ancy/tools/internal/files"
	"ancy/tools/internal/protocol"
)

const (
	maxMatches   = 200
	maxLineBytes = 300
)

type match struct {
	Path string `json:"path"`
	Line int    `json:"line,omitempty"`
	Text string `json:"text,omitempty"`
}

type result struct {
	Matches   []match `json:"matches"`
	Truncated bool    `json:"truncated"`
	Skipped   int     `json:"skipped"` // binary, oversized or unreadable files
}

// Search matches a regular expression against file paths or file lines.
func Search(root string, args json.RawMessage) (any, error) {
	var a struct {
		Pattern *string `json:"pattern"`
		Path    string  `json:"path"`
		Mode    string  `json:"mode"`
	}
	if err := protocol.DecodeArgs(args, &a); err != nil {
		return nil, err
	}
	if a.Pattern == nil || *a.Pattern == "" {
		return nil, protocol.Errorf("bad_request", "pattern is required")
	}
	if a.Mode == "" {
		a.Mode = "content"
	}
	if a.Mode != "content" && a.Mode != "names" {
		return nil, protocol.Errorf("bad_request", `mode must be "content" or "names"`)
	}
	re, err := regexp.Compile(*a.Pattern)
	if err != nil {
		return nil, protocol.Errorf("bad_request", "invalid pattern (RE2 syntax, no lookaround or backreferences): %v", err)
	}

	scope := "."
	if a.Path != "" {
		if scope, err = files.Within(root, a.Path); err != nil {
			return nil, err
		}
	}
	all, err := listFiles(root)
	if err != nil {
		return nil, protocol.Errorf("io_error", "listing files with git: %v", err)
	}
	var paths []string
	for _, p := range all {
		if scope == "." || p == scope || strings.HasPrefix(p, scope+string(filepath.Separator)) {
			paths = append(paths, p)
		}
	}

	res := result{Matches: []match{}}
	// Files are searched in parallel, one batch at a time, so that results keep
	// their order and the search can stop early.
	workers := runtime.NumCPU()
	for len(paths) > 0 && len(res.Matches) <= maxMatches {
		batch := paths[:min(len(paths), workers)]
		paths = paths[len(batch):]
		found := make([][]match, len(batch))
		skipped := make([]bool, len(batch))
		var wg sync.WaitGroup
		for i, p := range batch {
			wg.Go(func() { found[i], skipped[i] = searchFile(root, p, a.Mode, re) })
		}
		wg.Wait()
		for i := range batch {
			res.Matches = append(res.Matches, found[i]...)
			if skipped[i] {
				res.Skipped++
			}
		}
	}
	if len(res.Matches) > maxMatches {
		res.Matches, res.Truncated = res.Matches[:maxMatches], true
	}
	return res, nil
}

func searchFile(root, path, mode string, re *regexp.Regexp) (found []match, skipped bool) {
	// git also lists deleted files, symlinks and submodule folders.
	if !files.IsRegular(root, path) {
		return nil, false
	}
	if mode == "names" {
		if re.MatchString(filepath.ToSlash(path)) {
			found = []match{{Path: filepath.ToSlash(path)}}
		}
		return found, false
	}
	data, err := files.Text(root, path)
	if err != nil {
		return nil, true
	}
	n := 0
	for line := range strings.Lines(string(data)) {
		n++
		line = strings.TrimRight(line, "\r\n")
		if at := re.FindStringIndex(line); at != nil {
			found = append(found, match{filepath.ToSlash(path), n, excerpt(line, at[0])})
			if len(found) > maxMatches {
				break
			}
		}
	}
	return found, false
}

// excerpt shortens a long line to the part around the match at byte offset at.
func excerpt(line string, at int) string {
	if len(line) <= maxLineBytes {
		return line
	}
	start := max(0, min(at-maxLineBytes/4, len(line)-maxLineBytes))
	end := start + maxLineBytes
	for start > 0 && !utf8.RuneStart(line[start]) {
		start--
	}
	for end < len(line) && !utf8.RuneStart(line[end]) {
		end--
	}
	out := line[start:end]
	if start > 0 {
		out = "…" + out
	}
	if end < len(line) {
		out += "…"
	}
	return out
}
