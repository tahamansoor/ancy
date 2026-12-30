package files

import (
	"crypto/rand"
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"

	"ancy/tools/internal/protocol"
)

type writeResult struct {
	Hash string `json:"hash"`
}

// Write creates a file, or replaces one whose hash matches expected_hash.
func Write(root string, args json.RawMessage) (any, error) {
	var a struct {
		Path         *string `json:"path"`
		Content      *string `json:"content"`
		ExpectedHash *string `json:"expected_hash"`
	}
	if err := protocol.DecodeArgs(args, &a); err != nil {
		return nil, err
	}
	if a.Path == nil || *a.Path == "" || a.Content == nil {
		return nil, protocol.Errorf("bad_request", "path and content are required")
	}
	return save(root, *a.Path, []byte(*a.Content), a.ExpectedHash)
}

// Edit replaces the one occurrence of old_text with new_text.
func Edit(root string, args json.RawMessage) (any, error) {
	var a struct {
		Path         *string `json:"path"`
		OldText      *string `json:"old_text"`
		NewText      *string `json:"new_text"`
		ExpectedHash *string `json:"expected_hash"`
	}
	if err := protocol.DecodeArgs(args, &a); err != nil {
		return nil, err
	}
	// A missing new_text must not pass as "", which would delete old_text.
	if a.Path == nil || *a.Path == "" || a.OldText == nil || *a.OldText == "" ||
		a.NewText == nil || a.ExpectedHash == nil {
		return nil, protocol.Errorf("bad_request",
			"path, non-empty old_text, new_text and expected_hash are required")
	}

	data, _, err := load(root, *a.Path)
	if err != nil {
		return nil, err
	}
	if hashOf(data) != *a.ExpectedHash {
		return nil, stale(*a.Path)
	}
	content, oldText, newText := string(data), *a.OldText, *a.NewText

	// Models send "\n". Convert to CRLF if the whole file uses it, or if the
	// file is mixed and old_text only matches that way.
	crlf := strings.Count(content, "\r\n")
	allCRLF := crlf > 0 && crlf == strings.Count(content, "\n")
	if allCRLF || (crlf > 0 && !strings.Contains(content, oldText)) {
		oldText, newText = toCRLF(oldText), toCRLF(newText)
	}

	// Comparing first and last position also catches overlapping matches.
	first := strings.Index(content, oldText)
	if first < 0 {
		return nil, protocol.Errorf("no_match", "old_text was not found in %s", *a.Path)
	}
	if first != strings.LastIndex(content, oldText) {
		return nil, protocol.Errorf("multiple_matches",
			"old_text occurs more than once in %s; include more surrounding lines", *a.Path)
	}
	content = content[:first] + newText + content[first+len(oldText):]
	return save(root, *a.Path, []byte(content), a.ExpectedHash)
}

func toCRLF(s string) string {
	return strings.ReplaceAll(strings.ReplaceAll(s, "\r\n", "\n"), "\n", "\r\n")
}

func stale(path string) error {
	return protocol.Errorf("stale_file", "%s changed since it was read; read it again", path)
}

func exists(path string) error {
	return protocol.Errorf("already_exists", "%s already exists; read it before overwriting", path)
}

// save writes data to a temporary file and then moves it into place, so a file
// is never left half written. expected is nil only when creating a new file.
func save(root, path string, data []byte, expected *string) (any, error) {
	if err := checkText(path, data); err != nil {
		return nil, err
	}
	rel, err := relative(root, path)
	if err != nil {
		return nil, err
	}
	dir, err := os.OpenRoot(root)
	if err != nil {
		return nil, protocol.Errorf("io_error", "cannot open project root: %v", err)
	}
	defer dir.Close()

	// unchanged confirms the target is still what the caller thinks it is.
	mode := fs.FileMode(0o666) // reduced by the umask
	unchanged := func() error {
		info, err := dir.Lstat(rel)
		switch {
		case errors.Is(err, fs.ErrNotExist):
			if expected != nil {
				return stale(path)
			}
			return nil
		case err != nil:
			return openError(root, rel, path, err)
		case info.Mode()&fs.ModeSymlink != 0:
			return protocol.Errorf("bad_request", "%s is a symlink; change its target instead", path)
		case !info.Mode().IsRegular():
			return protocol.Errorf("bad_request", "%s is not a regular file", path)
		case expected == nil:
			return exists(path)
		}
		current, perm, err := load(root, rel)
		if err != nil {
			return err
		}
		if hashOf(current) != *expected {
			return stale(path)
		}
		mode = perm
		return nil
	}
	if err := unchanged(); err != nil {
		return nil, err
	}

	parent := filepath.Dir(rel)
	if err := dir.MkdirAll(parent, 0o777); err != nil {
		return nil, openError(root, rel, path, err)
	}
	tmp := filepath.Join(parent, ".ancy-tmp-"+rand.Text())
	f, err := dir.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_EXCL, mode)
	if err != nil {
		return nil, openError(root, rel, path, err)
	}
	defer dir.Remove(tmp) // does nothing once the file has been renamed

	_, err = f.Write(data)
	if err == nil && expected != nil {
		err = f.Chmod(mode) // keep the original permissions despite the umask
	}
	if err == nil {
		err = f.Sync()
	}
	if closeErr := f.Close(); err == nil {
		err = closeErr
	}
	if err != nil {
		return nil, protocol.Errorf("io_error", "writing %s: %v", path, err)
	}

	// Check again just before the move, in case the file changed meanwhile.
	if err := unchanged(); err != nil {
		return nil, err
	}
	if expected == nil {
		// Unlike rename, link never replaces a file that just appeared.
		err = dir.Link(tmp, rel)
		if errors.Is(err, fs.ErrExist) {
			return nil, exists(path)
		}
	} else {
		err = dir.Rename(tmp, rel)
	}
	if err != nil {
		return nil, protocol.Errorf("io_error", "writing %s: %v", path, err)
	}
	return writeResult{Hash: hashOf(data)}, nil
}
