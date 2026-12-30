package files

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"ancy/tools/internal/protocol"
)

func call(t *testing.T, tool protocol.Tool, root string, args map[string]any) (string, string) {
	t.Helper()
	raw, err := json.Marshal(args)
	if err != nil {
		t.Fatal(err)
	}
	res, err := tool(root, raw)
	var e *protocol.Error
	if errors.As(err, &e) {
		return "", e.Code
	}
	if err != nil {
		t.Fatal(err)
	}
	return res.(writeResult).Hash, ""
}

func content(t *testing.T, path string) string {
	t.Helper()
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return string(data)
}

type m = map[string]any

func TestWrite(t *testing.T) {
	root := project(t)
	path := filepath.Join(root, "new", "dir", "f.sh")

	hash, code := call(t, Write, root, m{"path": "new/dir/f.sh", "content": "one\n"})
	if code != "" || hash != hashOf([]byte("one\n")) {
		t.Fatalf("create: %q %q", hash, code)
	}
	if err := os.Chmod(path, 0o751); err != nil {
		t.Fatal(err)
	}
	next, code := call(t, Write, root, m{"path": "new/dir/f.sh", "content": "two\n", "expected_hash": hash})
	info, _ := os.Stat(path)
	if code != "" || content(t, path) != "two\n" || info.Mode().Perm() != 0o751 {
		t.Fatalf("overwrite: %q, mode %v", code, info.Mode())
	}
	if _, code = call(t, Write, root, m{"path": "new/dir/f.sh", "content": "x", "expected_hash": hash}); code != "stale_file" {
		t.Errorf("old hash: %q", code)
	}
	if _, code = call(t, Write, root, m{"path": "new/dir/f.sh", "content": "x"}); code != "already_exists" {
		t.Errorf("no hash: %q", code)
	}
	if content(t, path) != "two\n" || next == hash {
		t.Error("a refused write changed the file")
	}
	if left, _ := filepath.Glob(filepath.Join(root, "new", "dir", ".ancy-tmp-*")); left != nil {
		t.Errorf("temporary files left: %v", left)
	}
}

func TestWriteRefuses(t *testing.T) {
	root := project(t)
	cases := []struct {
		args m
		code string
	}{
		{m{"path": "../secret", "content": "x"}, "outside_project"},
		{m{"path": "outdir/new", "content": "x"}, "outside_project"},
		{m{"path": "outdir/deeper/new", "content": "x"}, "outside_project"},
		{m{"path": "outdir/secret", "content": "x", "expected_hash": hashOf([]byte("secret\n"))}, "outside_project"},
		{m{"path": "outlink", "content": "x"}, "bad_request"},
		{m{"path": "sub/inside", "content": "x"}, "bad_request"},
		{m{"path": "sub", "content": "x"}, "bad_request"},
		{m{"path": "gone", "content": "x", "expected_hash": "sha256:0"}, "stale_file"},
		{m{"path": "nul", "content": "a\x00"}, "not_text"},
		{m{"path": "big", "content": strings.Repeat("x", maxFileBytes+1)}, "too_large"},
		{m{"path": "nocontent"}, "bad_request"},
	}
	for _, c := range cases {
		if _, code := call(t, Write, root, c.args); code != c.code {
			t.Errorf("%v: got %q, want %q", c.args["path"], code, c.code)
		}
	}
	tmp := filepath.Dir(root)
	if content(t, filepath.Join(tmp, "secret")) != "secret\n" {
		t.Error("a file outside the project changed")
	}
	for _, name := range []string{"new", "deeper"} {
		if _, err := os.Stat(filepath.Join(tmp, name)); err == nil {
			t.Errorf("%s was created outside the project", name)
		}
	}
}

func TestEdit(t *testing.T) {
	cases := []struct{ before, old, new, after, code string }{
		{"a\nb\nc\n", "b\n", "B\n", "a\nB\nc\n", ""},
		{"a\nb\n", "b\n", "", "a\n", ""},
		{"a\r\nb\r\nc\r\n", "a\nb\n", "x\ny\n", "x\r\ny\r\nc\r\n", ""},
		{"a\r\nb\r\n", "b", "b\nnew", "a\r\nb\r\nnew\r\n", ""},
		{"a\r\nb\r\n", "\nb", "\nB", "a\r\nB\r\n", ""},
		{"a\r\nb\nc", "c", "C\nd", "a\r\nb\nC\nd", ""},
		{"abc", "z", "y", "abc", "no_match"},
		{"x x", "x", "y", "x x", "multiple_matches"},
		{"aaa", "aa", "b", "aaa", "multiple_matches"},
		{"abc", "", "y", "abc", "bad_request"},
		{"abc", "b", "\x00", "abc", "not_text"},
	}
	for _, c := range cases {
		root := t.TempDir()
		path := filepath.Join(root, "f")
		if err := os.WriteFile(path, []byte(c.before), 0o644); err != nil {
			t.Fatal(err)
		}
		_, code := call(t, Edit, root, m{"path": "f", "old_text": c.old, "new_text": c.new,
			"expected_hash": hashOf([]byte(c.before))})
		if code != c.code || content(t, path) != c.after {
			t.Errorf("%q %q: got %q %q", c.before, c.old, code, content(t, path))
		}
	}
}

func TestEditRefuses(t *testing.T) {
	root := project(t)
	good := hashOf([]byte("b\n"))
	cases := []struct {
		args m
		code string
	}{
		{m{"path": "sub/b.txt", "old_text": "b", "new_text": "c", "expected_hash": "sha256:0"}, "stale_file"},
		{m{"path": "sub/b.txt", "old_text": "b", "new_text": "c"}, "bad_request"},
		{m{"path": "sub/b.txt", "old_text": "b", "expected_hash": good}, "bad_request"},
		{m{"path": "missing", "old_text": "b", "new_text": "c", "expected_hash": good}, "not_found"},
		{m{"path": "outdir/secret", "old_text": "s", "new_text": "c", "expected_hash": good}, "outside_project"},
	}
	for _, c := range cases {
		if _, code := call(t, Edit, root, c.args); code != c.code {
			t.Errorf("%v: got %q, want %q", c.args, code, c.code)
		}
	}
	if content(t, filepath.Join(root, "sub", "b.txt")) != "b\n" {
		t.Error("a refused edit changed the file")
	}
}
