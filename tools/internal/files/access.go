package files

import "os"

// These give other tools the same path and text rules as read and write.

// Within checks that path exists inside root and returns it relative to root.
func Within(root, path string) (string, error) {
	rel, err := relative(root, path)
	if err != nil {
		return "", err
	}
	dir, err := os.OpenRoot(root)
	if err != nil {
		return "", openError(root, rel, path, err)
	}
	defer dir.Close()
	if _, err := dir.Stat(rel); err != nil {
		return "", openError(root, rel, path, err)
	}
	return rel, nil
}

// IsRegular reports whether path is an existing regular file, not a symlink.
func IsRegular(root, path string) bool {
	dir, err := os.OpenRoot(root)
	if err != nil {
		return false
	}
	defer dir.Close()
	info, err := dir.Lstat(path)
	return err == nil && info.Mode().IsRegular()
}

// Text returns the content of a text file inside root.
func Text(root, path string) ([]byte, error) {
	data, _, err := load(root, path)
	return data, err
}
