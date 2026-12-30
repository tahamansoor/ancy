package shell

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"

	"ancy/tools/internal/protocol"
)

func run(t *testing.T, root string, args map[string]any) (result, string) {
	t.Helper()
	raw, _ := json.Marshal(args)
	res, err := Run(root, raw)
	var e *protocol.Error
	if errors.As(err, &e) {
		return result{}, e.Code
	}
	if err != nil {
		t.Fatal(err)
	}
	return res.(result), ""
}

// dead waits for the process whose pid is in file to disappear.
func dead(t *testing.T, file string) {
	t.Helper()
	data, err := os.ReadFile(file)
	if err != nil {
		t.Fatal(err)
	}
	pid, err := strconv.Atoi(strings.TrimSpace(string(data)))
	if err != nil {
		t.Fatal(err)
	}
	for range 100 {
		stat, err := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat")
		if err != nil || strings.Contains(string(stat), ") Z ") {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	syscall.Kill(pid, syscall.SIGKILL)
	t.Errorf("process %d is still running", pid)
}

func TestRun(t *testing.T) {
	root := t.TempDir()
	res, code := run(t, root, map[string]any{"command": "pwd; echo oops >&2; exit 3"})
	real, _ := filepath.EvalSymlinks(root)
	if code != "" || res.ExitCode != 3 || res.Stdout != real+"\n" || res.Stderr != "oops\n" || res.TimedOut || res.Truncated {
		t.Errorf("got %q %+v", code, res)
	}
	res, _ = run(t, root, map[string]any{"command": "cat; printf 'a\\377b'"})
	if res.ExitCode != 0 || res.Stdout != "a\uFFFDb" {
		t.Errorf("stdin and bad bytes: %+v", res)
	}
}

func TestSecretsAreHidden(t *testing.T) {
	t.Setenv("ANTHROPIC_API_KEY", "k")
	t.Setenv("ANTHROPIC_AUTH_TOKEN", "t")
	t.Setenv("GEMINI_API_KEY", "g")
	t.Setenv("GOOGLE_API_KEY", "o")
	t.Setenv("OTHER", "kept")
	res, _ := run(t, t.TempDir(), map[string]any{"command": `echo "$ANTHROPIC_API_KEY$ANTHROPIC_AUTH_TOKEN$GEMINI_API_KEY$GOOGLE_API_KEY$OTHER"`})
	if res.Stdout != "kept\n" {
		t.Errorf("got %q", res.Stdout)
	}
}

func TestTimeoutKillsChildren(t *testing.T) {
	root := t.TempDir()
	start := time.Now()
	res, _ := run(t, root, map[string]any{"command": "echo early; sleep 30 & echo $! > pid; wait", "timeout_ms": 300})
	if !res.TimedOut || res.ExitCode != 137 || res.Stdout != "early\n" || time.Since(start) > 5*time.Second {
		t.Errorf("got %+v after %v", res, time.Since(start))
	}
	dead(t, filepath.Join(root, "pid"))
}

func TestBackgroundChildIsKilled(t *testing.T) {
	root := t.TempDir()
	start := time.Now()
	res, code := run(t, root, map[string]any{"command": "sleep 30 & echo $! > pid; echo done"})
	if code != "" || res.ExitCode != 0 || res.TimedOut || res.Stdout != "done\n" || time.Since(start) > 5*time.Second {
		t.Errorf("got %q %+v after %v", code, res, time.Since(start))
	}
	dead(t, filepath.Join(root, "pid"))
}

func TestEndlessOutputIsCapped(t *testing.T) {
	res, _ := run(t, t.TempDir(), map[string]any{"command": "echo first; yes", "timeout_ms": 500})
	if !res.TimedOut || !res.Truncated || !strings.HasPrefix(res.Stdout, "first\n") || len(res.Stdout) > headBytes+tailBytes+100 {
		t.Errorf("timed out %v, truncated %v, %d bytes", res.TimedOut, res.Truncated, len(res.Stdout))
	}
	res, _ = run(t, t.TempDir(), map[string]any{"command": "seq 100000; echo last"})
	if !res.Truncated || !strings.HasSuffix(res.Stdout, "100000\nlast\n") {
		t.Errorf("the end must be kept")
	}
}

func TestRefuses(t *testing.T) {
	for _, args := range []map[string]any{
		{}, {"command": "  "},
		{"command": "true", "timeout_ms": 0},
		{"command": "true", "timeout_ms": maxTimeoutMS + 1},
	} {
		if _, code := run(t, t.TempDir(), args); code != "bad_request" {
			t.Errorf("%v: got %q", args, code)
		}
	}
}
