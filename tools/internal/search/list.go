package search

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
)

// git runs git in root. Settings that would let a repository's own config run a
// program are overridden, and inherited GIT_* variables are dropped.
func git(root string, args ...string) ([]byte, error) {
	cmd := exec.Command("git", append([]string{"-C", root, "-c", "core.fsmonitor=false"}, args...)...)
	cmd.Env = slices.DeleteFunc(os.Environ(), func(v string) bool { return strings.HasPrefix(v, "GIT_") })
	out, err := cmd.Output()
	var exit *exec.ExitError
	if errors.As(err, &exit) {
		err = errors.New(strings.TrimSpace(string(exit.Stderr)))
	}
	return out, err
}

// inRepo reports whether git can list root as part of a repository. A folder
// that an outer repository ignores does not count, or it would look empty.
func inRepo(root string) bool {
	out, err := git(root, "rev-parse", "--is-inside-work-tree")
	if err != nil || strings.TrimSpace(string(out)) != "true" {
		return false
	}
	_, ignored := git(root, "check-ignore", "-q", ".")
	return ignored != nil
}

// listFiles returns every file under root that .gitignore does not exclude,
// sorted, with paths relative to root.
func listFiles(root string) ([]string, error) {
	var args []string
	if !inRepo(root) {
		// Without a repository, an empty temporary one gives the same rules.
		tmp, err := os.MkdirTemp("", "ancy-git-")
		if err != nil {
			return nil, err
		}
		defer os.RemoveAll(tmp)
		if _, err := git(root, "init", "--quiet", "--bare", tmp); err != nil {
			return nil, err
		}
		args = []string{"--git-dir=" + tmp, "--work-tree=."}
	}
	out, err := git(root, append(args, "ls-files", "-z", "--cached", "--others", "--exclude-standard")...)
	if err != nil {
		return nil, err
	}
	files := strings.FieldsFunc(string(out), func(r rune) bool { return r == 0 })
	// git names a nested repository "name/" without looking inside it.
	var all []string
	for _, f := range files {
		if !strings.HasSuffix(f, "/") {
			all = append(all, f)
			continue
		}
		inner, err := listFiles(filepath.Join(root, f))
		if err != nil {
			return nil, err
		}
		for _, name := range inner {
			all = append(all, filepath.Join(f, name))
		}
	}
	slices.Sort(all)
	return slices.Compact(all), nil
}
