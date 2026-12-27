package protocol

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestServe(t *testing.T) {
	tools := map[string]Tool{
		"ok":    func(string, json.RawMessage) (any, error) { return map[string]int{"n": 1}, nil },
		"panic": func(string, json.RawMessage) (any, error) { panic("boom") },
	}
	request := func(tool string) string {
		return `{"protocol":1,"tool":"` + tool + `","root":"/p","args":{}}`
	}
	cases := []struct{ name, in, code string }{
		{"success", request("ok"), ""},
		{"not json", "nope", "bad_request"},
		{"two objects", request("ok") + request("ok"), "bad_request"},
		{"wrong version", `{"protocol":2,"new":true}`, "unsupported_protocol"},
		{"unknown field", `{"protocol":1,"Tool":"ok","root":"/p","args":{}}`, "bad_request"},
		{"relative root", `{"protocol":1,"tool":"ok","root":"p","args":{}}`, "bad_request"},
		{"args not object", `{"protocol":1,"tool":"ok","root":"/p","args":null}`, "bad_request"},
		{"unknown tool", request("missing"), "unknown_tool"},
		{"panic", request("panic"), "internal"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			var out strings.Builder
			if err := Serve(strings.NewReader(c.in), &out, tools); err != nil {
				t.Fatal(err)
			}
			var resp response
			if err := json.Unmarshal([]byte(out.String()), &resp); err != nil {
				t.Fatal(err)
			}
			code := ""
			if resp.Error != nil {
				code = resp.Error.Code
			}
			if code != c.code || resp.OK != (c.code == "") {
				t.Errorf("got %s, want code %q", out.String(), c.code)
			}
		})
	}
}
