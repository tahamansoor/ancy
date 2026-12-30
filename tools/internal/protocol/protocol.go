// Package protocol implements version 1 of docs/protocol.md.
package protocol

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path/filepath"
)

const Version = 1

// Error is a failure reported to the caller in the response.
type Error struct {
	Code    string         `json:"code"`
	Message string         `json:"message"`
	Details map[string]any `json:"details,omitempty"`
}

func (e *Error) Error() string { return e.Code + ": " + e.Message }

// Errorf builds an Error with a formatted message.
func Errorf(code, format string, args ...any) *Error {
	return &Error{Code: code, Message: fmt.Sprintf(format, args...)}
}

// Tool runs one call. root is absolute and args is a JSON object.
type Tool func(root string, args json.RawMessage) (any, error)

type response struct {
	Protocol int    `json:"protocol"`
	OK       bool   `json:"ok"`
	Result   any    `json:"result,omitempty"`
	Error    *Error `json:"error,omitempty"`
}

// Serve reads one request from in and writes one response to out. The returned
// error is non-nil only if no response could be written.
func Serve(in io.Reader, out io.Writer, tools map[string]Tool) error {
	resp := response{Protocol: Version, OK: true}
	result, err := dispatch(in, tools)
	if err != nil {
		var e *Error
		if !errors.As(err, &e) {
			e = Errorf("internal", "%v", err)
		}
		resp.OK, resp.Error = false, e
	} else {
		resp.Result = result
	}
	return json.NewEncoder(out).Encode(resp)
}

func dispatch(in io.Reader, tools map[string]Tool) (result any, err error) {
	defer func() {
		if r := recover(); r != nil {
			result, err = nil, Errorf("internal", "tool panicked: %v", r)
		}
	}()

	data, err := io.ReadAll(in)
	if err != nil {
		return nil, Errorf("io_error", "reading request: %v", err)
	}
	// A map keeps field names case sensitive, unlike decoding into a struct.
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(data, &fields); err != nil {
		return nil, Errorf("bad_request", "request is not one JSON object: %v", err)
	}

	var version int
	if json.Unmarshal(fields["protocol"], &version) != nil {
		return nil, Errorf("bad_request", "protocol must be a number")
	}
	if version != Version {
		return nil, Errorf("unsupported_protocol", "protocol %d is not supported", version)
	}
	for name := range fields {
		switch name {
		case "protocol", "tool", "root", "args":
		default:
			return nil, Errorf("bad_request", "unknown field %q", name)
		}
	}

	var name, root string
	if json.Unmarshal(fields["tool"], &name) != nil || name == "" {
		return nil, Errorf("bad_request", "tool must be a non-empty string")
	}
	if json.Unmarshal(fields["root"], &root) != nil || !filepath.IsAbs(root) {
		return nil, Errorf("bad_request", "root must be an absolute path")
	}
	args := fields["args"]
	if !bytes.HasPrefix(args, []byte("{")) {
		return nil, Errorf("bad_request", "args must be an object")
	}
	tool, ok := tools[name]
	if !ok {
		return nil, Errorf("unknown_tool", "no tool named %q", name)
	}
	return tool(root, args)
}

// DecodeArgs decodes args into v and rejects unknown fields.
func DecodeArgs(args json.RawMessage, v any) error {
	dec := json.NewDecoder(bytes.NewReader(args))
	dec.DisallowUnknownFields()
	if err := dec.Decode(v); err != nil {
		return Errorf("bad_request", "invalid args: %v", err)
	}
	return nil
}
