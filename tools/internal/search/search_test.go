package search

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"ancy/tools/internal/protocol"
)

func write(t *testing.T, path, content string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), 0o644); err != nil {
		t.Fatal(err)
	}
}

func project(t *testing.T) string {
	t.Helper()
	tmp := t.TempDir()
	root := filepath.Join(tmp, "project")
	write(t, filepath.Join(tmp, "secret"), "needle outside\n")
	for path, content := range map[string]string{
		".gitignore":     "ignored.txt\nbuild/\n*.log\n!keep.log\n",
		"a.txt":          "x\nneedle one\r\n",
		"sub/b.txt":      "needle two\n",
		"sub/.gitignore": "local.txt\n",
		"sub/local.txt":  "needle\n",
		"ignored.txt":    "needle\n",
		"build/out.txt":  "needle\n",
		"x.log":          "needle\n",
		"keep.log":       "needle kept\n",
		"binary":         "needle\x00",
	} {
		write(t, filepath.Join(root, path), content)
	}
	if err := os.Symlink("../secret", filepath.Join(root, "outlink")); err != nil {
		t.Fatal(err)
	}
	return root
}

func run(t *testing.T, root string, args map[string]any) (result, string) {
	t.Helper()
	raw, _ := json.Marshal(args)
	res, err := Search(root, raw)
	var e *protocol.Error
	if errors.As(err, &e) {
		return result{}, e.Code
	}
	if err != nil {
		t.Fatal(err)
	}
	return res.(result), ""
}

func lines(r result) []string {
	var out []string
	for _, m := range r.Matches {
		out = append(out, fmt.Sprintf("%s:%d:%s", m.Path, m.Line, m.Text))
	}
	return out
}

func TestSearch(t *testing.T) {
	// The same rules must hold with and without a repository.
	for _, repo := range []bool{false, true} {
		t.Run(fmt.Sprintf("repo=%v", repo), func(t *testing.T) {
			root := project(t)
			if repo {
				if _, err := git(root, "init", "--quiet"); err != nil {
					t.Fatal(err)
				}
			}
			res, code := run(t, root, map[string]any{"pattern": "needle"})
			want := []string{"a.txt:2:needle one", "keep.log:1:needle kept", "sub/b.txt:1:needle two"}
			if code != "" || !slices.Equal(lines(res), want) || res.Skipped != 1 || res.Truncated {
				t.Errorf("content: %q %v skipped %d", code, lines(res), res.Skipped)
			}
			res, _ = run(t, root, map[string]any{"pattern": "needle", "path": "sub"})
			if !slices.Equal(lines(res), want[2:]) {
				t.Errorf("scoped: %v", lines(res))
			}
			res, _ = run(t, root, map[string]any{"pattern": `\.txt$`, "mode": "names"})
			if !slices.Equal(lines(res), []string{"a.txt:0:", "sub/b.txt:0:"}) {
				t.Errorf("names: %v", lines(res))
			}
		})
	}
}

func TestIgnoredByOuterRepo(t *testing.T) {
	outer := t.TempDir()
	write(t, filepath.Join(outer, ".gitignore"), "project/\n")
	write(t, filepath.Join(outer, "project", "a"), "needle\n")
	if _, err := git(outer, "init", "--quiet"); err != nil {
		t.Fatal(err)
	}
	res, code := run(t, filepath.Join(outer, "project"), map[string]any{"pattern": "needle"})
	if code != "" || len(res.Matches) != 1 {
		t.Errorf("got %q %v", code, lines(res))
	}
}

func TestNestedRepo(t *testing.T) {
	root := t.TempDir()
	inner := filepath.Join(root, "inner")
	write(t, filepath.Join(inner, ".gitignore"), "skip\n")
	write(t, filepath.Join(inner, "kept"), "needle\n")
	write(t, filepath.Join(inner, "skip"), "needle\n")
	if _, err := git(inner, "init", "--quiet"); err != nil {
		t.Fatal(err)
	}
	for _, repo := range []bool{false, true} {
		if repo {
			if _, err := git(root, "init", "--quiet"); err != nil {
				t.Fatal(err)
			}
		}
		res, code := run(t, root, map[string]any{"pattern": "needle"})
		if code != "" || !slices.Equal(lines(res), []string{"inner/kept:1:needle"}) {
			t.Errorf("repo=%v: %q %v", repo, code, lines(res))
		}
	}
}

func TestLimits(t *testing.T) {
	root := t.TempDir()
	for i := range 50 {
		write(t, filepath.Join(root, fmt.Sprintf("f%02d", i)), strings.Repeat("hit\n", 10))
	}
	res, _ := run(t, root, map[string]any{"pattern": "hit"})
	last := res.Matches[len(res.Matches)-1]
	if !res.Truncated || len(res.Matches) != maxMatches || last.Path != "f19" || last.Line != 10 {
		t.Errorf("got %d matches, last %+v", len(res.Matches), last)
	}
	write(t, filepath.Join(root, "long"), strings.Repeat("é", 1000)+"needle"+strings.Repeat("é", 1000))
	res, _ = run(t, root, map[string]any{"pattern": "needle"})
	if text := res.Matches[0].Text; !strings.Contains(text, "needle") || len(text) > maxLineBytes+10 {
		t.Errorf("excerpt: %d bytes", len(text))
	}
}

func TestRefuses(t *testing.T) {
	root := project(t)
	for _, c := range []struct {
		args map[string]any
		code string
	}{
		{map[string]any{}, "bad_request"},
		{map[string]any{"pattern": "("}, "bad_request"},
		{map[string]any{"pattern": "x", "mode": "other"}, "bad_request"},
		{map[string]any{"pattern": "x", "path": ".."}, "outside_project"},
		{map[string]any{"pattern": "x", "path": "outlink"}, "outside_project"},
		{map[string]any{"pattern": "x", "path": "missing"}, "not_found"},
	} {
		if _, code := run(t, root, c.args); code != c.code {
			t.Errorf("%v: got %q, want %q", c.args, code, c.code)
		}
	}
}
