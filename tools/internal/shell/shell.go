// Package shell runs one command with a time limit and capped output.
//
// This is not a sandbox: a command can do anything the user can. The caller
// must get approval before running it.
package shell

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"os/signal"
	"slices"
	"strings"
	"syscall"
	"time"

	"ancy/tools/internal/protocol"
)

const (
	defaultTimeoutMS = 120_000
	maxTimeoutMS     = 600_000

	// Kept per stream. The end is larger because errors usually come last.
	headBytes = 20 << 10
	tailBytes = 30 << 10
)

// Credentials that ancy itself uses and commands have no need for.
var hidden = []string{
	"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY",
}

type result struct {
	ExitCode  int    `json:"exit_code"` // 128+signal if killed
	Stdout    string `json:"stdout"`
	Stderr    string `json:"stderr"`
	TimedOut  bool   `json:"timed_out"`
	Truncated bool   `json:"truncated"`
}

// capped keeps the start and end of a stream and drops the middle as it arrives.
type capped struct {
	head, tail []byte
	dropped    int
}

func (c *capped) Write(p []byte) (int, error) {
	n := len(p)
	take := min(headBytes-len(c.head), len(p))
	c.head = append(c.head, p[:take]...)
	c.tail = append(c.tail, p[take:]...)
	if extra := len(c.tail) - tailBytes; extra > 0 {
		c.dropped += extra
		c.tail = append(c.tail[:0], c.tail[extra:]...)
	}
	return n, nil
}

func (c *capped) String() string {
	s := string(c.head)
	if c.dropped > 0 {
		s += fmt.Sprintf("\n[... %d bytes omitted ...]\n", c.dropped)
	}
	return strings.ToValidUTF8(s+string(c.tail), "\uFFFD")
}

// Run runs a command with bash in the project root.
func Run(root string, args json.RawMessage) (any, error) {
	var a struct {
		Command   string `json:"command"`
		TimeoutMS *int   `json:"timeout_ms"`
	}
	if err := protocol.DecodeArgs(args, &a); err != nil {
		return nil, err
	}
	if strings.TrimSpace(a.Command) == "" {
		return nil, protocol.Errorf("bad_request", "command is required")
	}
	timeout := defaultTimeoutMS
	if a.TimeoutMS != nil {
		timeout = *a.TimeoutMS
	}
	if timeout < 1 || timeout > maxTimeoutMS {
		return nil, protocol.Errorf("bad_request", "timeout_ms must be between 1 and %d", maxTimeoutMS)
	}

	// The command gets its own process group, so Ctrl-C no longer reaches it
	// directly. Catch it here and kill the group.
	interrupted, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM, syscall.SIGHUP)
	defer stop()
	ctx, cancel := context.WithTimeout(interrupted, time.Duration(timeout)*time.Millisecond)
	defer cancel()

	cmd := exec.CommandContext(ctx, "bash", "-c", a.Command)
	cmd.Dir = root
	cmd.Env = slices.DeleteFunc(os.Environ(), func(v string) bool {
		name, _, _ := strings.Cut(v, "=")
		return slices.Contains(hidden, name)
	})
	var stdout, stderr capped
	cmd.Stdout, cmd.Stderr = &stdout, &stderr // stdin stays empty
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	killGroup := func() error { return syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL) }
	cmd.Cancel = killGroup
	cmd.WaitDelay = time.Second // don't wait on a child that holds the pipes

	if err := cmd.Start(); err != nil {
		return nil, protocol.Errorf("io_error", "cannot start the command: %v", err)
	}
	err := cmd.Wait()
	killGroup() // nothing the command left behind keeps running

	if interrupted.Err() != nil {
		return nil, protocol.Errorf("io_error", "the command was interrupted")
	}
	var exit *exec.ExitError
	if err != nil && !errors.As(err, &exit) && !errors.Is(err, exec.ErrWaitDelay) && ctx.Err() == nil {
		return nil, protocol.Errorf("io_error", "running the command: %v", err)
	}
	code := cmd.ProcessState.ExitCode()
	if status, ok := cmd.ProcessState.Sys().(syscall.WaitStatus); ok && status.Signaled() {
		code = 128 + int(status.Signal())
	}
	return result{
		ExitCode: code,
		Stdout:   stdout.String(),
		Stderr:   stderr.String(),
		// A command that finished just as time ran out did not time out.
		TimedOut:  errors.Is(ctx.Err(), context.DeadlineExceeded) && code != 0,
		Truncated: stdout.dropped+stderr.dropped > 0,
	}, nil
}
