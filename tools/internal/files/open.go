// Package files holds the tools that read and change project files.
package files

import (
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"syscall"

	"ancy/tools/internal/protocol"
)

// open opens a regular file for reading and guarantees it lies inside root.
// path may be relative to root or absolute.
func open(root, path string) (*os.File, error) {
	rel, err := relative(root, path)
	if err != nil {
		return nil, err
	}

	// os.Root refuses to follow symlinks out of the project, even if the
	// link is swapped while we are opening it.
	dir, err := os.OpenRoot(root)
	if err != nil {
		return nil, protocol.Errorf("io_error", "cannot open project root: %v", err)
	}
	defer dir.Close()

	// O_NONBLOCK keeps a named pipe from hanging the open.
	f, err := dir.OpenFile(rel, os.O_RDONLY|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, openError(root, rel, path, err)
	}
	info, err := f.Stat()
	if err != nil {
		f.Close()
		return nil, protocol.Errorf("io_error", "%v", err)
	}
	if !info.Mode().IsRegular() {
		f.Close()
		return nil, protocol.Errorf("bad_request", "%s is not a regular file", path)
	}
	return f, nil
}

// relative turns a relative or absolute path into one relative to root.
func relative(root, path string) (string, error) {
	rel := filepath.Clean(path)
	if filepath.IsAbs(rel) {
		r, err := filepath.Rel(root, rel)
		if err != nil {
			return "", outside(path)
		}
		rel = r
	}
	if !filepath.IsLocal(rel) {
		return "", outside(path)
	}
	return rel, nil
}

func outside(path string) error {
	return protocol.Errorf("outside_project", "%s is outside the project", path)
}

// openError picks the error code after os.Root has already refused the path.
func openError(root, rel, path string, err error) error {
	// For a file that does not exist yet, judge its nearest existing parent.
	full := filepath.Join(root, rel)
	target, targetErr := filepath.EvalSymlinks(full)
	for errors.Is(targetErr, fs.ErrNotExist) && full != root {
		full = filepath.Dir(full)
		target, targetErr = filepath.EvalSymlinks(full)
	}
	base, baseErr := filepath.EvalSymlinks(root)
	if targetErr == nil && baseErr == nil {
		r, relErr := filepath.Rel(base, target)
		if relErr != nil || r == ".." || strings.HasPrefix(r, "../") {
			return outside(path)
		}
	}
	if errors.Is(err, fs.ErrNotExist) {
		return protocol.Errorf("not_found", "%s does not exist", path)
	}
	return protocol.Errorf("io_error", "cannot open %s: %v", path, err)
}
