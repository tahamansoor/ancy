package files

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"

	"ancy/tools/internal/protocol"
)

// project builds <tmp>/project, plus a secret outside it that must stay unreadable.
func project(t *testing.T) string {
	t.Helper()
	tmp := t.TempDir()
	root := filepath.Join(tmp, "project")
	must := func(err error) {
		if err != nil {
			t.Fatal(err)
		}
	}
	write := func(path, content string) {
		must(os.MkdirAll(filepath.Dir(path), 0o755))
		must(os.WriteFile(path, []byte(content), 0o644))
	}
	write(filepath.Join(tmp, "secret"), "secret\n")
	write(filepath.Join(tmp, "project-other", "secret"), "secret\n")
	write(filepath.Join(root, "a.txt"), "one\ntwo\r\nthree")
	write(filepath.Join(root, "empty"), "")
	write(filepath.Join(root, "sub", "b.txt"), "b\n")
	write(filepath.Join(root, "binary"), "a\x00b")
	write(filepath.Join(root, "latin1"), "caf\xe9")
	write(filepath.Join(root, "long"), strings.Repeat("é", maxOutputBytes))
	write(filepath.Join(root, "many"), strings.Repeat("123456789\n", maxOutputBytes/5))
	write(filepath.Join(root, "huge"), strings.Repeat("x", maxFileBytes+1))
	must(os.Symlink("../a.txt", filepath.Join(root, "sub", "inside")))
	must(os.Symlink("../secret", filepath.Join(root, "outlink")))
	must(os.Symlink(filepath.Join(tmp, "secret"), filepath.Join(root, "abslink")))
	must(os.Symlink("..", filepath.Join(root, "outdir")))
	must(syscall.Mkfifo(filepath.Join(root, "pipe"), 0o644))
	return root
}

func read(root, args string) (readResult, string) {
	res, err := Read(root, json.RawMessage(args))
	if err != nil {
		var e *protocol.Error
		if errors.As(err, &e) {
			return readResult{}, e.Code
		}
		return readResult{}, err.Error()
	}
	return res.(readResult), ""
}

func TestRead(t *testing.T) {
	root := project(t)
	abs, _ := json.Marshal(filepath.Join(root, "a.txt"))
	cases := []struct {
		args, content string
		end           int
	}{
		{`{"path":"a.txt"}`, "one\ntwo\r\nthree", 3},
		{`{"path":"a.txt","start_line":2,"end_line":2}`, "two\r\n", 2},
		{`{"path":"a.txt","start_line":3,"end_line":99}`, "three", 3},
		{`{"path":` + string(abs) + `,"end_line":1}`, "one\n", 1},
		{`{"path":"sub/inside","end_line":1}`, "one\n", 1},
		{`{"path":"sub/../sub/b.txt"}`, "b\n", 1},
		{`{"path":"empty"}`, "", 0},
	}
	for _, c := range cases {
		res, code := read(root, c.args)
		if code != "" || res.Content != c.content || res.EndLine != c.end || res.Truncated {
			t.Errorf("%s: got %+v %q", c.args, res, code)
		}
	}

	whole, _ := read(root, `{"path":"a.txt"}`)
	part, _ := read(root, `{"path":"a.txt","end_line":1}`)
	if whole.Hash != part.Hash || !strings.HasPrefix(whole.Hash, "sha256:") {
		t.Errorf("hash must cover the whole file: %s, %s", whole.Hash, part.Hash)
	}
}

func TestReadTruncates(t *testing.T) {
	root := project(t)
	many, _ := read(root, `{"path":"many"}`)
	if !many.Truncated || len(many.Content) != maxOutputBytes || many.EndLine != maxOutputBytes/10 {
		t.Errorf("many: len %d, end %d, truncated %v", len(many.Content), many.EndLine, many.Truncated)
	}
	long, _ := read(root, `{"path":"long"}`)
	if !long.Truncated || long.Content != strings.Repeat("é", maxOutputBytes/2) {
		t.Errorf("long: len %d, truncated %v", len(long.Content), long.Truncated)
	}
}

func TestReadRefuses(t *testing.T) {
	root := project(t)
	cases := map[string]string{
		`{"path":"../secret"}`:               "outside_project",
		`{"path":"sub/../../secret"}`:        "outside_project",
		`{"path":"/etc/passwd"}`:             "outside_project",
		`{"path":"../project-other/secret"}`: "outside_project",
		`{"path":"outlink"}`:                 "outside_project",
		`{"path":"abslink"}`:                 "outside_project",
		`{"path":"outdir/secret"}`:           "outside_project",
		`{"path":"missing"}`:                 "not_found",
		`{"path":"binary"}`:                  "not_text",
		`{"path":"latin1"}`:                  "not_text",
		`{"path":"huge"}`:                    "too_large",
		`{"path":"sub"}`:                     "bad_request",
		`{"path":"pipe"}`:                    "bad_request",
		`{}`:                                 "bad_request",
		`{"path":"a.txt","start_line":0}`:    "bad_request",
		`{"path":"a.txt","start_line":4}`:    "bad_request",
		`{"path":"a.txt","end_line":0}`:      "bad_request",
		`{"path":"a.txt","line":1}`:          "bad_request",
	}
	for args, want := range cases {
		if res, code := read(root, args); code != want {
			t.Errorf("%s: got %q %q, want %q", args, code, res.Content, want)
		}
	}
}
